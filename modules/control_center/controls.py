"""Exclusive hardware access and five-channel captures for the control center."""
import base64
from functools import lru_cache
from io import BytesIO
from math import atan2, hypot, pi
from threading import Event, Lock, RLock, Thread, Timer, current_thread
from time import monotonic
from uuid import uuid4

import numpy as np
from scipy.io import wavfile
from scipy.signal import find_peaks
from serial.tools import list_ports

from .motion import advance, integrate, pulse_settings
from .challenge import (
    ALIGNMENT_TOLERANCE_RAD,
    ARRIVAL_TOLERANCE_CM,
    BRAKE_TRIGGER_TOLERANCE_CM,
    CORRECTION_TOLERANCE_RAD,
    distance_to_segment,
    heading_from_displacement,
    new_challenge_model,
    plan_waypoint_approach,
    predict_steering_duration,
    target_geometry,
    wrap_angle,
)
from ..manager import manager
from ..module1.kitt import KITT
from ..module2.recording import load_reference_signal, record_pulses, send_pulse_and_record
from ..module3.calibrate_mics import estimate_microphones, measure_pulses
from ..module3.grid import travel_samples
from ..module3.localization import LocalizationCh2ParabolicFastGridNoCutVectorRefine


REVERSE_BRAKE_DURATION_S = 0.5


def microphone_positions(rows):
    positions = np.asarray(rows)
    if (positions.shape != (5, 3) or positions.dtype.kind not in "iuf"
            or not np.isfinite(positions).all()):
        raise ValueError("Expected five numeric [x, y, z] microphone positions in cm.")
    return positions.astype(float)


def signal_settings(data):
    carrier = data.get("carrier_hz", manager.BEACON_CARRIER_FREQUENCY)
    volume = data.get("volume", 100)
    if type(carrier) is not int or not manager.BEACON_BIT_FREQUENCY < carrier <= 20000:
        raise ValueError("Choose a carrier from 3001 to 20000 Hz.")
    if type(volume) is not int or not 0 <= volume <= 100:
        raise ValueError("Choose a simulated volume from 0 to 100%.")
    return carrier, volume


def wav_data(samples, rate):
    audio = BytesIO()
    wavfile.write(audio, rate, samples.astype(np.float32))
    return base64.b64encode(audio.getvalue()).decode()


@lru_cache(maxsize=8)
def simulated_finder(rate, carrier, bit_count, geometry):
    # On-off keying, one 32-bit code word followed by silence.
    bit = manager.BEACON_BIT_FREQUENCY
    samples = np.arange(round(rate * bit_count / bit))
    index = samples * bit // rate
    code = np.array([int(b) for b in f"{manager.BEACON_CODE:032b}"])
    pulse = np.zeros(len(samples))
    active = index < len(code)
    pulse[active] = code[index[active]] * np.sin(2*np.pi*carrier*samples[active]/rate)
    return LocalizationCh2ParabolicFastGridNoCutVectorRefine(
        pulse, rate, bit, bit_count, bit/bit_count, mic_positions=geometry, source_height=27)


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
        self.burst_timer = None
        self.challenge_thread = None
        self.challenge_cancel = Event()
        # Serialize normal drives, the watchdog timer, and autonomous stop.
        self.challenge_drive_lock = RLock()
        self.challenge_beacon_lock = Lock()
        self.challenge_status_lock = Lock()
        self.challenge_started_at = None
        self.challenge_type = "A"
        self.challenge_previous_beacon_hz = None
        self.challenge_beacon_changed = False
        self.challenge_status = {
            "state": "idle",
            "message": "Challenge A is ready.",
            "elapsed": 0.0,
        }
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
        with self.challenge_drive_lock:
            self.generation += 1
            if self.timer:
                self.timer.cancel()
            if self.car:
                self.car.stop()

    def expire(self, generation):
        with self.lock:
            with self.challenge_drive_lock:
                if generation == self.generation:
                    self.halt()

    def disconnect(self):
        self.cancel_burst()
        self.stop_challenge()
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
            self.track.diagnostics = {}
            self.track.message = "Waiting for a pulse"

        def capture():
            stream = record_pulses(self.car, device, self.rate)
            # print(device, self.rate)
            try:
                for index, window in enumerate(stream, 1):
                    if self.stop_tracking.is_set():
                        break
                    position, info = finder.check_window(window, self.car.BEACON_CARRIER_FREQUENCY)
                    self.track.append(index * finder.N_seg / self.rate, position, info)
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
        with self.challenge_drive_lock:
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
            self.car.set_angle(150 + 30 * steer)
            self.car.set_speed(150 + 10 * throttle)

    def _set_challenge_status(self, state, message, **details):
        elapsed = 0.0
        if self.challenge_started_at is not None:
            elapsed = round(monotonic() - self.challenge_started_at, 1)
        status = {
            "state": state,
            "message": message,
            "elapsed": elapsed,
            "challenge_type": self.challenge_type,
            **details,
        }
        with self.challenge_status_lock:
            self.challenge_status = status

    def challenge_status_snapshot(self):
        with self.challenge_status_lock:
            status = dict(self.challenge_status)
        if status["state"] in (
            "starting", "probing", "turning", "correcting", "driving",
            "reverse_braking", "braking", "waypoint_wait"
        ) and self.challenge_started_at is not None:
            status["elapsed"] = round(monotonic() - self.challenge_started_at, 1)
        return status

    def _challenge_is_active(self):
        return self.challenge_status_snapshot()["state"] in (
            "starting", "probing", "turning", "correcting", "driving",
            "reverse_braking", "braking", "waypoint_wait"
        )

    def start_challenge(self, targets, device, geometry=None, challenge_type="A"):
        if not isinstance(device, int) or isinstance(device, bool):
            raise ValueError(
                f"Select a five-channel microphone input before starting Challenge {challenge_type}."
            )
        if challenge_type not in ("A", "B"):
            raise ValueError("Choose Challenge A or B.")
        targets = np.asarray(targets, dtype=float)
        expected_targets = 1 if challenge_type == "A" else 2
        if (targets.shape == (2,) and challenge_type == "A"):
            targets = targets.reshape(1, 2)
        if (targets.shape != (expected_targets, 2)
                or not np.all(np.isfinite(targets))
                or not np.all((0 <= targets) & (targets <= 460))):
            raise ValueError(
                f"Enter {expected_targets} destination(s) within the 460 cm field."
            )
        target_list = targets.tolist()
        approach = (
            plan_waypoint_approach(target_list[0], target_list[1])
            if challenge_type == "B" else None
        )
        if self.challenge_thread and self.challenge_thread.is_alive():
            raise ValueError("A challenge is already running.")

        self.end_tracking()
        previous_beacon_hz = None if self.burst_timer else self.beacon_hz
        self.challenge_previous_carrier = self.car.BEACON_CARRIER_FREQUENCY
        default_beacon_hz = manager.BEACON_BIT_FREQUENCY / manager.BEACON_REPETITION_COUNT
        self.manual_beacon(default_beacon_hz)
        self.challenge_previous_beacon_hz = previous_beacon_hz
        self.challenge_beacon_changed = True
        try:
            self.start_tracking(device, geometry)
        except Exception:
            self._restore_challenge_beacon()
            raise
        self.challenge_cancel = Event()
        self.challenge_started_at = monotonic()
        self.challenge_type = challenge_type
        self._set_challenge_status(
            "starting",
            f"Waiting for a live starting position for Challenge {challenge_type}.",
            challenge_type=challenge_type,
            targets=target_list,
        )
        self.challenge_thread = Thread(
            target=self._run_challenge_route,
            args=(target_list, challenge_type, approach, self.challenge_cancel),
            daemon=True,
        )
        self.challenge_thread.start()
        return self.challenge_status_snapshot()

    def stop_challenge(self):
        if not self._challenge_is_active():
            return self.challenge_status_snapshot()

        self.challenge_cancel.set()
        with self.challenge_drive_lock:
            self.halt()
        worker = self.challenge_thread
        if worker and worker is not current_thread():
            worker.join(timeout=3)
        self.end_tracking()
        self._restore_challenge_beacon()
        if self._challenge_is_active():
            self._set_challenge_status("stopped", "Challenge stopped.")
        return self.challenge_status_snapshot()

    def _restore_challenge_beacon(self):
        with self.challenge_beacon_lock:
            if not self.challenge_beacon_changed:
                return
            previous_beacon_hz = self.challenge_previous_beacon_hz
            self.challenge_beacon_changed = False
            self.challenge_previous_beacon_hz = None
            if self.car:
                self.manual_beacon(previous_beacon_hz, self.challenge_previous_carrier)

    def _run_challenge_route(self, targets, challenge_type, approach, cancel):
        model = new_challenge_model([230, 230], pi / 2)
        waypoint_index = 0
        target = targets[waypoint_index]
        staging_point = approach["staging_point"] if approach else None
        staging_reached = challenge_type != "B"
        waypoint_wait_until = None
        latest_fix = None
        last_fix_at = None
        previous_fix = None
        probe_origin = None
        probe_started_at = None
        model_heading_at_last_fix = None
        position = None
        heading = None
        phase = "probing"
        command_throttle = 0
        command_steer = 0
        turn_deadline = None
        awaiting_heading_fix = False
        steering_prediction = 0.0
        reverse_deadline = None
        measured_speed = 0.0
        stopped_fixes = 0
        last_model_update = monotonic()
        try:
            while not cancel.wait(.1):
                now = monotonic()
                model_elapsed = min(.5, max(.001, now - last_model_update))
                last_model_update = now
                model_throttle = 0 if command_throttle < 0 else command_throttle
                while model_elapsed > 0:
                    step = min(.025, model_elapsed)
                    advance(model, model_throttle, command_steer, step)
                    model_elapsed -= step

                tracking = self.track.snapshot()
                points = tracking["points"]
                new_fix = False
                previous_position = (
                    [float(previous_fix[1]), float(previous_fix[2])]
                    if previous_fix is not None else None
                )
                if points:
                    fix = tuple(points[-1])
                    if fix != latest_fix:
                        latest_fix = fix
                        new_fix = True
                        position = [float(fix[1]), float(fix[2])]
                        last_fix_at = monotonic()
                        if previous_fix is None:
                            probe_origin = position.copy()
                            model.position = np.asarray(position, dtype=float) / 100
                            model.velocity = 0.0
                        else:
                            dx = position[0] - previous_fix[1]
                            dy = position[1] - previous_fix[2]
                            travel_cm = hypot(dx, dy)
                            sample_dt = float(fix[0]) - float(previous_fix[0])
                            if sample_dt > 0:
                                measured_speed = min(
                                    2.0, travel_cm / (100 * sample_dt)
                                )
                                model.velocity = (
                                    .65 * model.velocity + .35 * measured_speed
                                )
                            model.position = np.asarray(position, dtype=float) / 100
                            if heading is None:
                                target_geometry(position, target, 0.0)
                                if probe_origin is None:
                                    raise RuntimeError("The initial probe position was not captured.")
                                heading = heading_from_displacement(
                                    probe_origin, position
                                )
                                if heading is not None:
                                    phase = "starting"
                                    model.orientation = heading
                                    model_heading_at_last_fix = heading
                            elif phase not in (
                                "reverse_braking", "braking", "waypoint_wait"
                            ) and travel_cm >= 2:
                                predicted_heading = model.orientation
                                course = atan2(dy, dx)
                                model_turn = wrap_angle(
                                    predicted_heading - model_heading_at_last_fix
                                )
                                measured_heading = wrap_angle(course + model_turn / 2)
                                heading = wrap_angle(
                                    predicted_heading
                                    + .65 * wrap_angle(measured_heading - predicted_heading)
                                )
                            if heading is not None:
                                model.orientation = heading
                                model_heading_at_last_fix = heading
                        previous_fix = fix

                if position is None:
                    if now - self.challenge_started_at > 5:
                        message = tracking["message"]
                        if message == "Waiting for a pulse":
                            message = "No live microphone positions were received."
                        raise RuntimeError(message)
                    self._set_challenge_status(
                        "probing", "Waiting for the first live position."
                    )
                    continue
                if last_fix_at is None or now - last_fix_at > 2:
                    raise RuntimeError(
                        "Live position updates stopped; KITT was stopped for safety."
                    )

                if heading is None:
                    target_geometry(position, target, 0.0)
                    if probe_started_at is None:
                        probe_started_at = now
                    if now - probe_started_at > 2.5:
                        raise RuntimeError(
                            "Could not estimate the starting heading from the forward probe."
                        )
                    command_throttle, command_steer = 1, 0
                    self.drive(command_throttle, command_steer)
                    probe_distance = hypot(
                        position[0] - probe_origin[0],
                        position[1] - probe_origin[1],
                    )
                    self._set_challenge_status(
                        "probing",
                        "Driving straight briefly to estimate the starting heading.",
                        position=position,
                        probe_distance_cm=round(probe_distance, 1),
                        target=target,
                    )
                    continue

                target = targets[waypoint_index]
                if phase == "waypoint_wait":
                    if waypoint_wait_until is None:
                        raise RuntimeError("The waypoint wait deadline was not set.")
                    wait_remaining = waypoint_wait_until - now
                    if wait_remaining > 0:
                        self._set_challenge_status(
                            "waypoint_wait",
                            "Stopped at destination 2; waiting 10 seconds before destination 3.",
                            position=position,
                            distance_cm=round(
                                target_geometry(position, target, heading)[0], 1
                            ),
                            wait_remaining_seconds=round(wait_remaining, 1),
                            waypoint=2,
                            target=target,
                            targets=targets,
                        )
                        continue
                    waypoint_wait_until = None
                    phase = "starting"
                    turn_deadline = None
                    awaiting_heading_fix = False

                target_distance, _, _, _ = target_geometry(position, target, heading)
                guidance_target = target
                if challenge_type == "B" and waypoint_index == 0 and not staging_reached:
                    stage_distance = hypot(
                        position[0] - staging_point[0],
                        position[1] - staging_point[1],
                    )
                    stage_passed = (
                        new_fix and previous_position is not None
                        and distance_to_segment(
                            previous_position, position, staging_point
                        ) <= ARRIVAL_TOLERANCE_CM
                    )
                    if stage_distance <= ARRIVAL_TOLERANCE_CM or stage_passed:
                        staging_reached = True
                    else:
                        guidance_target = staging_point
                _, error, _, _ = target_geometry(position, guidance_target, heading)
                distance = target_distance

                if phase == "reverse_braking":
                    if reverse_deadline is None:
                        raise RuntimeError("The reverse-braking deadline was not set.")
                    if now < reverse_deadline:
                        command_throttle, command_steer = -1, 0
                        self.drive(command_throttle, command_steer)
                        self._set_challenge_status(
                            "reverse_braking",
                            "Applying the short reverse-braking pulse.",
                            position=position,
                            distance_cm=round(distance, 1),
                            speed_mps=round(measured_speed, 2),
                            target=target,
                        )
                        continue
                    self.halt()
                    command_throttle = command_steer = 0
                    phase = "braking"
                    reverse_deadline = None
                    stopped_fixes = 0

                target_near = distance <= BRAKE_TRIGGER_TOLERANCE_CM
                target_crossed = (
                    new_fix and previous_position is not None
                    and distance_to_segment(previous_position, position, target)
                    <= BRAKE_TRIGGER_TOLERANCE_CM
                )
                if (phase not in ("reverse_braking", "braking")
                        and (target_near or target_crossed)):
                    if max(measured_speed, model.velocity) > .08:
                        phase = "reverse_braking"
                        reverse_deadline = now + REVERSE_BRAKE_DURATION_S
                        command_throttle, command_steer = -1, 0
                        self.drive(command_throttle, command_steer)
                        self._set_challenge_status(
                            "reverse_braking",
                            "Destination reached; applying a "
                            f"{REVERSE_BRAKE_DURATION_S:.1f}-second reverse-braking pulse.",
                            position=position,
                            distance_cm=round(distance, 1),
                            speed_mps=round(measured_speed, 2),
                            target=target,
                        )
                        continue
                    phase = "braking"
                    command_throttle = command_steer = 0
                    stopped_fixes = 0
                    self.halt()

                if phase == "braking":
                    if new_fix:
                        if measured_speed <= .08:
                            stopped_fixes += 1
                        else:
                            stopped_fixes = 0
                    if stopped_fixes >= 2:
                        if distance <= ARRIVAL_TOLERANCE_CM:
                            if challenge_type == "B" and waypoint_index == 0:
                                waypoint_index = 1
                                staging_reached = True
                                phase = "waypoint_wait"
                                waypoint_wait_until = now + 10
                                turn_deadline = None
                                awaiting_heading_fix = False
                                self._set_challenge_status(
                                    "waypoint_wait",
                                    "Stopped at destination 2; waiting 10 seconds before destination 3.",
                                    position=position,
                                    distance_cm=round(distance, 1),
                                    wait_remaining_seconds=10.0,
                                    waypoint=2,
                                    target=targets[1],
                                    targets=targets,
                                )
                                continue
                            cancel.set()
                            with self.challenge_drive_lock:
                                self.halt()
                            self.end_tracking()
                            self._restore_challenge_beacon()
                            self._set_challenge_status(
                                "complete",
                                f"Challenge {challenge_type} complete. KITT is stationary within {ARRIVAL_TOLERANCE_CM} cm of the destination.",
                                position=position,
                                distance_cm=round(distance, 1),
                                speed_mps=round(measured_speed, 2),
                                target=target,
                                challenge_type=challenge_type,
                            )
                            return
                        model.velocity = measured_speed
                        phase = "turning" if abs(error) > ALIGNMENT_TOLERANCE_RAD else "driving"
                        turn_deadline = None
                        awaiting_heading_fix = False
                        stopped_fixes = 0
                    else:
                        self._set_challenge_status(
                            "braking",
                            "Checking that KITT has stopped after braking.",
                            position=position,
                            distance_cm=round(distance, 1),
                            speed_mps=round(measured_speed, 2),
                            target=target,
                        )
                        continue

                if phase == "starting":
                    phase = (
                        "turning" if abs(error) > ALIGNMENT_TOLERANCE_RAD else "driving"
                    )
                if phase == "driving" and abs(error) > CORRECTION_TOLERANCE_RAD:
                    phase = "correcting"
                    turn_deadline = None
                    awaiting_heading_fix = False

                if phase in ("turning", "correcting"):
                    if abs(error) <= ALIGNMENT_TOLERANCE_RAD:
                        phase = "driving"
                        turn_deadline = None
                        awaiting_heading_fix = False
                        steering_prediction = 0.0
                        command_throttle, command_steer = 1, 0
                        self.drive(command_throttle, command_steer)
                        message = "Aligned; driving toward the destination."
                    else:
                        desired_steer = 1 if error > 0 else -1
                        if new_fix:
                            turn_deadline = None
                            awaiting_heading_fix = False
                        if (not awaiting_heading_fix
                                and (turn_deadline is None or desired_steer != command_steer)):
                            steering_prediction = predict_steering_duration(
                                model, error, desired_steer
                            )
                            turn_deadline = now + steering_prediction
                        if not awaiting_heading_fix and now >= turn_deadline:
                            command_steer = 0
                            awaiting_heading_fix = True
                            message = "Model-predicted steering burst finished; checking heading."
                        else:
                            command_steer = desired_steer
                            message = (
                                "Turning toward the destination; model predicts "
                                f"{steering_prediction:.2f} s."
                                if phase == "turning" else
                                "Correcting direction; model predicts "
                                f"{steering_prediction:.2f} s."
                            )
                        command_throttle = 1
                        self.drive(command_throttle, command_steer)
                    self._set_challenge_status(
                        phase, message,
                        position=position,
                        distance_cm=round(distance, 1),
                        speed_mps=round(measured_speed, 2),
                        steering_seconds=round(steering_prediction, 2),
                        target=target,
                    )
                    continue

                command_throttle, command_steer = 1, 0
                self.drive(command_throttle, command_steer)
                self._set_challenge_status(
                    "driving",
                    "Driving toward the destination; checking heading.",
                    position=position,
                    distance_cm=round(distance, 1),
                    speed_mps=round(measured_speed, 2),
                    target=target,
                )
        except Exception as error:
            cancel.set()
            with self.challenge_drive_lock:
                self.halt()
            try:
                self.end_tracking()
                self._restore_challenge_beacon()
            finally:
                self._set_challenge_status("error", str(error), target=target)

    def cancel_burst(self):
        if self.burst_timer:
            self.burst_timer.cancel()
            self.burst_timer = None

    def finish_burst(self):
        with self.lock:
            if current_thread() is self.burst_timer and self.car:
                self.manual_beacon()

    def manual_beacon(self, hz=None, carrier=manager.BEACON_CARRIER_FREQUENCY, pulses=None):
        if self.worker and self.worker.is_alive():
            raise ValueError("Press Stop in Beacon to end tracking before changing the signal.")
        self.cancel_burst()
        self.car.stop_beacon()
        self.beacon_hz = None
        self.car.BEACON_CARRIER_FREQUENCY = carrier if hz else manager.BEACON_CARRIER_FREQUENCY
        count = manager.BEACON_REPETITION_COUNT if hz is None else round(manager.BEACON_BIT_FREQUENCY / hz)
        self.car.BEACON_REPETITION_COUNT = count
        # print(hz, count)
        self.car.configure_beacon()
        if hz is not None:
            self.car.start_beacon()
            self.beacon_hz = manager.BEACON_BIT_FREQUENCY / count
            if pulses:
                self.burst_timer = Timer((pulses-.5)/self.beacon_hz, self.finish_burst)
                self.burst_timer.daemon = True
                self.burst_timer.start()
        return {"hz": self.beacon_hz, "carrier_hz": self.car.BEACON_CARRIER_FREQUENCY}

    def simulation_finder(self, geometry, carrier, hz):
        rows = None if geometry is None else tuple(map(tuple, microphone_positions(geometry)))
        return simulated_finder(self.rate, carrier, round(manager.BEACON_BIT_FREQUENCY/hz), rows)

    def simulate_audio(self, xy, count, hz, geometry=None,
                       carrier=manager.BEACON_CARRIER_FREQUENCY, volume=100):
        xy = np.asarray(xy, dtype=float)
        if xy.shape != (2,) or not np.all((0 <= xy) & (xy <= 460)):
            raise ValueError("Enter field coordinates between 0 and 460 cm.")
        finder = self.simulation_finder(geometry, carrier, hz)
        delays = travel_samples([*xy, 27], finder.mic_positions, self.rate)
        pulse = finder.refSignal * (volume / 100)
        return np.tile(np.column_stack([np.roll(pulse, round(t)) for t in delays]), (count, 1))

    def reference_test(self, data, real):
        _, hz = pulse_settings(data)
        carrier, volume = signal_settings(data)
        if real:
            device = data.get("input")
            if not isinstance(device, int):
                raise ValueError("Select the five-channel input first.")
            if self.worker and self.worker.is_alive():
                raise ValueError("Stop live tracking before recording a reference.")
            self.halt()
            if self.burst_timer:
                raise ValueError("Wait for the burst to finish before recording a reference.")
            resume = self.beacon_hz
            previous = self.car.BEACON_CARRIER_FREQUENCY
            try:
                hz = self.manual_beacon(hz, carrier)["hz"]
                samples = send_pulse_and_record(self.car, device, duration=2, samplerate=self.rate)
            finally:
                self.manual_beacon(resume, previous)
        else:
            samples = self.simulate_audio(data.get("xy", [230, 230]), 4, hz, data.get("geometry"), carrier, volume)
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
        period = round(self.rate / hz)
        if not len(peaks):
            raise ValueError("No reference pulse detected.")
        center = peaks[len(peaks)//2]*block
        start = min(max(0, center-period//2), len(signal)-period)
        max_start = (len(signal)-2)*1000/self.rate
        # print(center, start, max_start)
        if data.get("start_ms") is not None:
            ms = float(data["start_ms"])
            if not 0 <= ms <= max_start:
                raise ValueError(f"Choose a start between 0 and {max_start:.2f} ms.")

            # UI milliseconds -> WAV sample index
            start = round(ms*self.rate/1000)
        # print(channel, start, period)
        end = start+period
        if data.get("end_ms") is not None:
            end = round(float(data["end_ms"])*self.rate/1000)
        if not start+1 < end <= len(signal):
            raise ValueError("Choose an end after the start within the recording.")
        clip = signal[start:end]
        # print(start, period, clip.shape)
        spectrum = np.abs(np.fft.rfft((clip-clip.mean()) * np.hanning(len(clip))))
        # Skip DC -> add 1 to bin index -> Hz
        dominant = float(np.argmax(spectrum[1:])+1) * self.rate / len(clip)
        # print(dominant, self.rate, len(clip))
        # Peak gaps in blocks -> seconds -> pulses/s
        intervals = np.diff(peaks)*block/self.rate
        measured = None if not len(intervals) else round(1/np.median(intervals), 2)
        # print(intervals, measured)
        return {"wav": wav_data(clip, self.rate), "preview": wav_data(clip, self.rate//4),
                "rate": self.rate, "capture_id": capture_id, "start_ms": start*1000/self.rate,
                "end_ms": end*1000/self.rate, "total_ms": len(signal)*1000/self.rate,
                "max_ms": max_start, "dominant_hz": round(dominant), "pulse_hz": measured,
                "channel": channel+1}

    def capture(self, data, real):
        carrier, volume = signal_settings(data)
        measure = data["action"] == "measure"
        count, hz = pulse_settings(data)
        finder = self.finder
        if real:
            device = data.get("input")
            if type(device) is not int:
                raise ValueError("Select a five-channel audio input.")
            self.halt()
            self.end_tracking()
            try:
                if not measure:
                    self.car.BEACON_CARRIER_FREQUENCY = carrier
                    self.car.BEACON_REPETITION_COUNT = round(manager.BEACON_BIT_FREQUENCY/hz)
                    self.car.configure_beacon()
                samples = send_pulse_and_record(self.car, device, duration=1, samplerate=self.rate)
            finally:
                if not measure:
                    self.manual_beacon()
        else:
            if count / hz > 15:
                raise ValueError("For WAV capture choose a burst of 15 seconds or less.")
            geometry = data.get("geometry")
            samples = self.simulate_audio(data["xy"], count, hz, geometry, carrier, volume)
            if measure:
                finder = self.simulation_finder(geometry, carrier, hz)
        if measure:
            return {"delays": measure_pulses(samples, finder, two_pulses=True).tolist()}
        channel = int(np.argmax(np.max(np.abs(samples),axis=0)))
        return {"wav": wav_data(samples, self.rate), "seconds": len(samples)/self.rate,
                "channel": channel+1, "preview": wav_data(samples[:,channel], self.rate//4)}

    def command(self, data):
        action = data["action"]
        if action == "challenge-approach":
            waypoint, destination = data["targets"]
            return plan_waypoint_approach(waypoint, destination)
        if action == "motion":
            dt, horizon = float(data["dt"]), float(data["horizon"])
            if not (0 < dt <= .25 and .25 <= horizon <= 3):
                raise ValueError("Invalid motion interval.")
            result = integrate(data["state"], data["throttle"], data["steer"], dt, horizon)
            # print(dt, horizon, result.get('acceleration'))
            if data.get("sample"):
                carrier, volume = signal_settings(data)
                if volume == 0:
                    result["measurement"] = None
                    return result
                finder = self.simulation_finder(data.get("geometry"), carrier, pulse_settings(data)[1])
                arrivals = travel_samples([*result["state"]["xy"], 27], finder.mic_positions, self.rate)
                window = np.column_stack([np.roll(finder.refSignal * (volume/100), round(t)) for t in arrivals])
                # print(arrivals, window.shape)
                result["measurement"] = finder.locate(window)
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
            if real and action == "challenge-status":
                return self.challenge_status_snapshot()
            if real and action == "challenge-start":
                targets = data.get("targets")
                if targets is None:
                    target = data.get("target")
                    targets = [] if target is None else [target]
                return self.start_challenge(
                    targets,
                    data.get("input"),
                    data.get("geometry"),
                    data.get("challenge_type", "A"),
                )
            if real and action == "challenge-stop":
                return self.stop_challenge()
            if real and action == "serial-query":
                if self._challenge_is_active():
                    raise ValueError("Stop Challenge A before sending a serial command.")
                return self.serial_query(data.get("query"))
            if real and action == "beacon-off":
                if self._challenge_is_active():
                    raise ValueError("Stop the challenge before stopping its beacon.")
                self.end_tracking()
                return self.manual_beacon()
            if real and action in ("beacon-on", "beacon-burst"):
                pulses, hz = pulse_settings(data)
                carrier, _ = signal_settings(data)
                return self.manual_beacon(hz, carrier, pulses if action == "beacon-burst" else None)
            if action == "reference":
                return self.reference_test(data, real)
            if real and self.beacon_hz and action in ("record", "measure", "track"):
                raise ValueError("Stop continuous transmission before starting this capture.")
            if action in ("record", "measure"):
                return self.capture(data, real)
            if real and action == "drive":
                if self._challenge_is_active():
                    raise ValueError("Stop Challenge A before using manual drive.")
                self.drive(data["throttle"], data["steer"])
            elif real and action == "track":
                if self._challenge_is_active():
                    raise ValueError("Stop Challenge A before changing tracking.")
                self.start_tracking(data.get("input"), data.get("geometry"))
            elif real and action == "end-track":
                if self._challenge_is_active():
                    raise ValueError("Stop Challenge A before stopping tracking.")
                self.end_tracking()
            elif real and action == "disconnect":
                self.disconnect()
            else:
                raise ValueError("Unknown control action.")
            return {}
