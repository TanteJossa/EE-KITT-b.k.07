"""Exclusive hardware access and five-channel captures for the control center."""
import base64
from io import BytesIO
from threading import Event, Lock, Thread, Timer
from uuid import uuid4

import numpy as np
from scipy.io import wavfile
from scipy.signal import find_peaks
from serial.tools import list_ports

from .motion import integrate, pulse_settings
from ..manager import manager
from ..module1.kitt import KITT
from ..module2.recording import load_reference_signal, record_pulses, send_pulse_and_record
from ..module3.calibrate_mics import estimate_microphones, measure_pulses
from ..module3.grid import travel_samples
from ..module3.localization import LocalizationCh2ParabolicFastGridNoCutVectorRefine


def wav_data(samples, rate, preview=False):
    audio = BytesIO()
    if preview:
        # A quarter-speed mono copy makes the 15 kHz pulse easier to hear.
        samples = samples - samples.mean()
        peak = np.max(np.abs(samples))
        if peak:
            samples = samples * (.8 / peak)
        samples = np.rint(samples * 32767).astype(np.int16)
        rate //= 4
    else:
        samples = samples.astype(np.float32)
    wavfile.write(audio, rate, samples)
    return base64.b64encode(audio.getvalue()).decode()


class Controls:
    def __init__(self, track):
        self.track = track
        self.stop_tracking = Event()
        self.worker = None
        self.reference_captures = {}
        self.lock = Lock()
        self.car = self.owner = self.timer = None
        self.generation = 0
        self.beacon_hz = None
        bit = manager.BEACON_BIT_FREQUENCY
        count = manager.BEACON_REPETITION_COUNT
        self.rate, self.reference = load_reference_signal(bit, count)
        # print(bit, count, self.rate, self.reference.shape)
        self.finder = LocalizationCh2ParabolicFastGridNoCutVectorRefine(
            self.reference, self.rate, bit, count, bit/count, source_height=27)

    def connect(self, port):
        if self.car:
            raise ValueError("A controller already owns the car.")
        if port not in {p.device for p in list_ports.comports()}:
            raise ValueError("Select an available COM port and scan again.")
        car = KITT(port, manager.BEACON_CARRIER_FREQUENCY, manager.BEACON_BIT_FREQUENCY,
                   manager.BEACON_REPETITION_COUNT, manager.BEACON_CODE)
        try:
            car.port.write_timeout = 2
            firmware = self.read_serial_reply(car, "V")
            # print(port, firmware)
            car.stop()
            car.configure_beacon()
        except Exception:
            car.close()
            raise
        self.car, self.owner = car, uuid4().hex
        # print(port, self.car.port.is_open)
        return {"token": self.owner, "firmware": firmware, "carrier_hz": car.BEACON_CARRIER_FREQUENCY,
                "bit_hz": car.BEACON_BIT_FREQUENCY}

    def halt(self):
        self.generation += 1
        if self.timer:
            self.timer.cancel()
        if self.car:
            self.car.stop()

    def expire(self, generation):
        with self.lock:
            # Ignore stale stop timers after a new drive command.
            if generation == self.generation:
                self.halt()

    def disconnect(self):
        if self.car:
            try:
                self.halt()
                self.end_tracking()
                self.car.stop_beacon()
            finally:
                self.beacon_hz = None
                self.car.close()
                self.car = self.owner = None

    def end_tracking(self):
        self.stop_tracking.set()
        if self.worker:
            self.worker.join()
            self.worker = None

    def start_tracking(self, device, geometry=None):
        if not isinstance(device, int):
            raise ValueError("Select a five-channel audio input.")
        self.end_tracking()
        finder = LocalizationCh2ParabolicFastGridNoCutVectorRefine(
            self.reference, self.rate, self.finder.bitfreq, self.finder.repcount,
            self.finder.reprate, mic_positions=geometry, source_height=27)
        if len(finder.mic_positions) != 5:
            raise ValueError("Tracking requires five microphones.")
        self.stop_tracking.clear()
        with self.track.lock:
            self.track.points.clear()
            self.track.message = "Waiting for a pulse"

        def capture():
            stream = record_pulses(self.car, device, self.rate)
            # print(device, self.rate)
            try:
                for index, window in enumerate(stream, 1):
                    if self.stop_tracking.is_set():
                        break
                    if np.max(np.abs(window)) >= .005:
                        self.track.append(index * finder.N_seg / self.rate, finder.locate(window))
            except Exception as error:
                with self.track.lock:
                    self.track.message = str(error)
                    self.track.points.clear()
            finally:
                stream.close()

        self.worker = Thread(target=capture, daemon=True)
        self.worker.start()

    def serial_query(self, query):
        if query not in ("V", "S", "Sv", "Sd"):
            raise ValueError("Choose a supported KITT status command.")
        self.halt()
        return {"reply": self.read_serial_reply(self.car, query)}

    @staticmethod
    def read_serial_reply(car, query):
        port = car.port
        previous_timeout = port.timeout
        # print(query, previous_timeout)
        try:
            port.timeout = 2

            # Flush old reply before checking the port.
            port.reset_input_buffer()
            car.send_command(query + "\n")
            reply = port.read_until(b"\x04", size=4096)
            # print(query, len(reply))
        finally:
            port.timeout = previous_timeout
        if not reply.endswith(b"\x04"):
            raise ValueError("No complete reply from KITT. Check the COM port and try again.")
        return reply[:-1].rstrip(b"\x00").decode("ascii", errors="replace").strip()

    def drive(self, throttle, steer):
        if throttle not in (-1, 0, 1) or steer not in (-1, 0, 1):
            raise ValueError("Invalid driving command.")
        if not throttle and not steer:
            self.halt()
            return
        self.generation += 1
        if self.timer:
            self.timer.cancel()
        self.timer = Timer(.45, self.expire, args=(self.generation,))
        # print(throttle, steer, self.generation)
        self.timer.daemon = True
        self.timer.start()
        self.car.set_angle(150 + 50 * steer)
        self.car.set_speed(150 + 15 * throttle)

    def manual_beacon(self, hz=None):
        if self.worker and self.worker.is_alive():
            raise ValueError("Stop live tracking before changing the beacon.")
        self.car.stop_beacon()
        self.beacon_hz = None
        count = manager.BEACON_REPETITION_COUNT if hz is None else round(manager.BEACON_BIT_FREQUENCY / hz)
        self.car.BEACON_REPETITION_COUNT = count
        # print(hz, count)
        self.car.configure_beacon()
        if hz is not None:
            self.car.start_beacon()
            self.beacon_hz = manager.BEACON_BIT_FREQUENCY / count
        return {"hz": self.beacon_hz}

    def simulate_audio(self, xy, count, hz):
        xy = np.asarray(xy, dtype=float)
        if xy.shape != (2,) or not np.all((0 <= xy) & (xy <= 460)):
            raise ValueError("Enter field coordinates between 0 and 460 cm.")
        delays = travel_samples([*xy, 27], self.finder.mic_positions, self.rate)
        # print(xy, delays)
        pulse = self.reference / np.max(np.abs(self.reference))
        period = round(self.rate / hz)
        # print(count, hz, period, len(pulse))
        pulse = np.pad(pulse, (0, max(0, period-len(pulse))))[:period]
        # channels = []
        # for t in delays:
        #     channels.append(np.roll(pulse, round(t)))
        # return np.tile(np.column_stack(channels), (count, 1))
        return np.tile(np.column_stack([np.roll(pulse, round(t)) for t in delays]), (count, 1))

    def reference_test(self, data, real):
        _, hz = pulse_settings(data)
        if real:
            device = data.get("input")
            if not isinstance(device, int):
                raise ValueError("Select the five-channel input first.")
            if self.worker and self.worker.is_alive():
                raise ValueError("Stop live tracking before recording a reference.")
            self.halt()
            resume = self.beacon_hz
            try:
                hz = self.manual_beacon(resume or hz)["hz"]
                samples = send_pulse_and_record(self.car, device, duration=2, samplerate=self.rate)
            finally:
                self.manual_beacon(resume)
        else:
            samples = self.simulate_audio(data.get("xy", [230, 230]), 4, hz)
        capture_id = uuid4().hex
        # print(samples.shape, hz)
        if len(self.reference_captures) >= 4:
            del self.reference_captures[next(iter(self.reference_captures))]
        self.reference_captures[capture_id] = (samples, hz)
        return self.reference_clip(capture_id, data)

    def reference_clip(self, capture_id, data):
        if capture_id not in self.reference_captures:
            raise ValueError("Reference capture expired. Record another test.")
        samples, hz = self.reference_captures[capture_id]
        selected = data.get("channel")
        if selected is None:
            channel = int(np.argmax(np.max(np.abs(samples), axis=0)))
        elif type(selected) is int and 1 <= selected <= samples.shape[1]:
            channel = selected - 1
        else:
            raise ValueError("Select microphone 1 through 5.")
        signal = samples[:, channel].astype(float)
        # print(selected, channel, signal.shape)
        block = self.rate // 1000
        # One mic -> whole blocks -> loudness per block. Drop leftover samples.
        frames = signal[:len(signal)//block*block].reshape(-1, block)
        levels = np.sqrt(np.mean(frames**2, axis=1))
        # print(channel, levels.min(), levels.max())
        if levels.max() < .001:
            raise ValueError("No clear reference pulse. Check microphone input and try again.")
        peaks, _ = find_peaks(np.pad(levels, 1), height=levels.max()*.35,
                              distance=max(1, int(self.rate / (block*hz)*.7)))
        peaks = peaks - 1
        # print(peaks, block)
        if not len(peaks):
            raise ValueError("No reference pulse detected.")
        # Start with the middle pulse plus a little silence on each side.
        first = last = peaks[len(peaks)//2]
        threshold = levels[first] * .1
        while first > 0 and levels[first-1] > threshold:
            first -= 1
        while last+1 < len(levels) and levels[last+1] > threshold:
            last += 1
        start = max(0, (first-2)*block)
        end = min(len(signal), (last+3)*block)
        total_ms = len(signal)*1000/self.rate
        if data.get("start_ms") is not None:
            start = round(float(data["start_ms"])*self.rate/1000)
        if data.get("end_ms") is not None:
            end = round(float(data["end_ms"])*self.rate/1000)
        if not (0 <= start and start+block <= end <= len(signal)):
            raise ValueError(f"Choose a trim of at least 1 ms within the {total_ms:.2f} ms recording.")
        clip = signal[start:end]
        spectrum = np.abs(np.fft.rfft((clip-clip.mean()) * np.hanning(len(clip))))
        # Skip DC -> add 1 to bin index -> Hz
        dominant = float(np.argmax(spectrum[1:])+1) * self.rate / len(clip)
        # print(dominant, self.rate, len(clip))
        # Peak gaps in blocks -> seconds -> pulses/s
        intervals = np.diff(peaks)*block/self.rate
        measured = None if not len(intervals) else round(1/np.median(intervals), 2)
        # print(intervals, measured)
        # print(start, end, len(clip), dominant)
        return {"wav": wav_data(clip, self.rate), "preview": wav_data(clip, self.rate, preview=True),
                "capture_id": capture_id, "start_ms": start*1000/self.rate,
                "end_ms": end*1000/self.rate, "total_ms": total_ms,
                "dominant_hz": round(dominant), "pulse_hz": measured, "channel": channel+1}
    def capture(self, data, real):
        if real:
            self.halt()
            self.end_tracking()
            device = data.get("input")
            if not isinstance(device, int):
                raise ValueError("Select a five-channel audio input.")
            samples = send_pulse_and_record(self.car, device, duration=1, samplerate=self.rate)
        else:
            count, hz = pulse_settings(data) if data["action"] == "record" else (2, 5)
            if count / hz > 15:
                raise ValueError("For WAV capture choose a burst of 15 seconds or less.")
            samples = self.simulate_audio(data["xy"], count, hz)
            # print(count, hz, samples.shape)
        if data["action"] == "measure":
            return {"delays": measure_pulses(samples, self.finder, two_pulses=True).tolist()}
        mic = np.argmax(np.max(np.abs(samples), axis=0))
        return {"wav": wav_data(samples, self.rate), "seconds": len(samples)/self.rate,
                "preview": wav_data(samples[:, mic], self.rate, preview=True), "channel": int(mic)+1}

    def command(self, data):
        action = data["action"]
        if action == "motion":
            dt, horizon = float(data["dt"]), float(data["horizon"])
            if not (0 < dt <= .25 and .25 <= horizon <= 3):
                raise ValueError("Invalid motion interval.")
            result = integrate(data["state"], data["throttle"], data["steer"], dt, horizon)
            # print(dt, horizon, result.get('acceleration'))
            if data.get("sample"):
                arrivals = travel_samples([*result["state"]["xy"], 27], self.finder.mic_positions, self.rate)
                window = np.column_stack([np.roll(self.reference, round(t)) for t in arrivals])
                # print(arrivals, window.shape)
                result["measurement"] = self.finder.locate(window)
            return result
        if action == "fit":
            xy, delays = data["positions"], data["delays"]
            mics, rms = estimate_microphones(xy, delays, self.rate)
            # print(mics, rms)
            return {"mic_positions": mics.round(2).tolist(), "source_height": 27,
                    "rms_samples": rms.round(2).tolist()}
        with self.lock:
            if action == "reference-clip":
                return self.reference_clip(data.get("capture_id"), data)
            if action == "connect":
                return self.connect(data["port"])
            real = data.get("mode") == "real"
            if real and (not self.car or data.get("token") != self.owner):
                raise ValueError("Connect this tab to the real car first.")
            if real and action == "serial-query":
                return self.serial_query(data.get("query"))
            if real and action in ("beacon-on", "beacon-off"):
                hz = pulse_settings(data)[1] if action == "beacon-on" else None
                return self.manual_beacon(hz)
            if action == "reference":
                return self.reference_test(data, real)
            if real and self.beacon_hz and action in ("record", "measure", "track"):
                raise ValueError("Stop continuous transmission before starting this capture.")
            if action in ("record", "measure"):
                return self.capture(data, real)
            if real and action == "drive":
                self.drive(data["throttle"], data["steer"])
            elif real and action == "track":
                self.start_tracking(data.get("input"), data.get("geometry"))
            elif real and action == "end-track":
                self.end_tracking()
            elif real and action == "disconnect":
                self.disconnect()
            else:
                raise ValueError("Unknown control action.")
            return {}
