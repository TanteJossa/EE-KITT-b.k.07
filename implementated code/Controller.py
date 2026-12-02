# Controller
from queue import Empty, Full, Queue
from threading import Event
import time
from pathlib import Path
from serial.tools import list_ports

import numpy as np
from scipy.io import wavfile
from serial import Serial
import sounddevice


class Controller:
    def __init__(
        self,
        beacon_carrier_frequency,
        beacon_bit_frequency,
        beacon_repetition_count,
        beacon_code,
    ):
        self.BEACON_CARRIER_FREQUENCY = beacon_carrier_frequency
        self.BEACON_BIT_FREQUENCY = beacon_bit_frequency
        self.BEACON_REPETITION_COUNT = beacon_repetition_count
        self.BEACON_CODE = beacon_code

        available_ports = list_ports.comports()
        if available_ports:
            print("Available serial ports:")
            for available_port in available_ports:
                print(f"  {available_port.device}: {available_port.description}")
        else:
            print("No serial ports detected.")

        print("Enter the comport that is in use for the KITT:")
        comportnumber = input()
        comport = f'COM{comportnumber}'
        self.port = Serial(comport, 115200, rtscts=True)
        time.sleep(0.1)  # Wait for the serial to open
        print(f"Serial port {self.port.port} opened")

        # # Initialize beacon parameters here using send_command
        # # Set carrier frequency, bit frequency, repetition count, and code pattern
        # F = 10000
        # F = F.to_bytes(2, byteorder="big")
        # B = 5000
        # B = B.to_bytes(2, byteorder="big")
        # R = 2500
        # R = R.to_bytes(2, byteorder="big")
        # C = 4294967295  #maximum = 4294967295
        # C = C.to_bytes(4, byteorder="big")
# 
        # self.port.write(b'F' + F + b'\n')    # carrier frequency
        # self.port.write(b'B' + B + b'\n')    # bit frequency
        # self.port.write(b'R' + R + b'\n')    # repetition count
        # self.port.write(b'C' + C + b'\n')   # code
        # self.port.flush()
        # pass  # Replace with actual initialization code

        #select the device for sounddevice
        print(sounddevice.query_devices())
        print("Enter the device number for sounddevice:")
        device_number = int(input())
        self.device = device_number

    def configure_beacon(self):
        F = self.BEACON_CARRIER_FREQUENCY
        F = F.to_bytes(2, byteorder="big")
        B = self.BEACON_BIT_FREQUENCY
        B = B.to_bytes(2, byteorder="big")
        R = self.BEACON_REPETITION_COUNT
        R = R.to_bytes(2, byteorder="big")
        C = self.BEACON_CODE
        C = C.to_bytes(4, byteorder="big")
        self.port.write(b'F' + F + b'\n')    # carrier frequency
        self.port.write(b'B' + B + b'\n')    # bit frequency
        self.port.write(b'R' + R + b'\n')    # repetition count
        self.port.write(b'C' + C + b'\n')   # code
        self.port.flush()

    def make_refsignal(self):
        """Configure the car's beacon and return one period of its reference signal."""
        reference_path = Path(__file__).resolve().parent.parent / "Recordings" / "refsignal.wav"
        sample_rate, signal = wavfile.read(reference_path)
        if signal.ndim != 1:
            raise ValueError(f"Expected a mono reference signal in '{reference_path}'.")

        bit_frequency = self.BEACON_BIT_FREQUENCY
        repetition_count = self.BEACON_REPETITION_COUNT
        period = sample_rate * repetition_count // bit_frequency
        frame_size = sample_rate // 1000
        if frame_size == 0:
            raise ValueError(f"Sample rate {sample_rate} is too low to find the reference pulse.")

        usable_length = len(signal) // frame_size * frame_size
        if usable_length == 0:
            raise ValueError("Reference signal is too short to contain a pulse.")
        frames = signal[:usable_length].astype(np.float64).reshape(-1, frame_size)
        levels = np.sqrt(np.mean(frames ** 2, axis=1))
        active = np.flatnonzero(levels > levels.max() * 0.1)
        if active.size == 0:
            raise ValueError("No active pulse was found in the reference signal.")

        gaps = np.flatnonzero(np.diff(active) > 1)
        pulse_start = active[0] * frame_size
        pulse_end = (active[gaps[0]] + 1 if gaps.size else active[-1] + 1) * frame_size
        pulse = signal[pulse_start:pulse_end]
        if len(pulse) > period:
            raise ValueError(
                f"Reference pulse ({len(pulse)} samples) exceeds its period ({period} samples)."
            )
        reference_signal = np.pad(pulse, (0, period - len(pulse)))

        self.configure_beacon()

        return sample_rate, reference_signal

    def send_pulse_and_record(
        self,
        duration=3,
        samplerate=48000,
        channels=5,
        device=None,
    ):
        """Record a finite microphone window while the beacon is transmitting."""
        if duration <= 0 or samplerate <= 0 or channels <= 0:
            raise ValueError("Duration, sample rate, and channel count must be positive.")
        if device is None:
            device = self.device

        frame_count = int(duration * samplerate) + samplerate
        with sounddevice.InputStream(
            samplerate=samplerate,
            channels=channels,
            device=device,
        ) as stream:
            stream.read(1)
            try:
                self.start_beacon()
                recording, _ = stream.read(frame_count)
            finally:
                self.stop_beacon()

        return recording

    def record_pulses(self, samplerate=48000, channels=5, device=None):
        """Yield one continuously recorded beacon period at a time."""
        if samplerate <= 0 or channels <= 0:
            raise ValueError("Sample rate and channel count must be positive.")
        if self.BEACON_BIT_FREQUENCY <= 0 or self.BEACON_REPETITION_COUNT <= 0:
            raise ValueError("Beacon frequencies and repetition count must be positive.")
        if device is None:
            device = self.device

        repetition_rate = self.BEACON_BIT_FREQUENCY / self.BEACON_REPETITION_COUNT
        frames_per_pulse = int(round(samplerate / repetition_rate))
        if frames_per_pulse <= 0:
            raise ValueError("Sample rate is too low to record a beacon period.")
        pulse_queue = Queue(maxsize=10)
        capture_enabled = Event()
        stream_error = Event()

        def capture_callback(indata, _frames, _time_info, status):
            if status:
                stream_error.set()
                raise sounddevice.CallbackAbort
            if capture_enabled.is_set():
                try:
                    pulse_queue.put_nowait(indata.copy())
                except Full:
                    stream_error.set()
                    raise sounddevice.CallbackAbort

        with sounddevice.InputStream(
            samplerate=samplerate,
            channels=channels,
            device=device,
            blocksize=frames_per_pulse,
            callback=capture_callback,
        ) as stream:
            if stream_error.is_set() or not stream.active:
                raise RuntimeError("Audio input stream failed to start.")
            try:
                capture_enabled.set()
                self.start_beacon()
                while True:
                    try:
                        yield pulse_queue.get(timeout=0.1)
                    except Empty:
                        if stream_error.is_set() or not stream.active:
                            raise RuntimeError(
                                "Audio stream stopped; recording could not keep up."
                            )
            finally:
                self.stop_beacon()

    def send_command(self, command):
        # Send the command string over the serial connection
        self.port.write(command.encode())
        pass

    def set_speed(self, speed):
        # Send the motor speed command using send_command
        command = f"M{speed}\n"  # f-string plaatst speed in de string
        self.port.write(command.encode('ascii'))
        # Use the format 'M<speed>\n'
        pass

    def set_angle(self, angle):
        # Send the steering angle command using send_command
        command = f"D{angle}\n"  # f-string plaatst speed in de string
        self.port.write(command.encode('ascii'))
        # Use the format 'D<angle>\n'
        pass

    def stop(self):
        # Stop the car by setting speed and angle to neutral (150)
        self.set_speed(150)
        self.set_angle(150)
        # Call set_speed and set_angle with 150
        pass

    def start_beacon(self):
        # Send commands to start the beacon
        # Use the command 'A1\n'
        self.port.write(b'A1\n')  # Turn beacon on
        self.port.flush()
        pass

    def stop_beacon(self):
        # Send commands to stop the beacon
        # Use the command 'A0\n'
        self.port.write(b'A0\n')  # Turn beacon off
        self.port.flush()
        pass

    def close(self):
        # Close the serial connection
        self.port.close()
        pass


    


if __name__ == "__main__":
    if __package__:
        from .Manager import create_controller
    else:
        from Manager import create_controller

    controller = create_controller()
    try:
        sample_rate, _ = controller.make_refsignal()
        recording = controller.send_pulse_and_record(samplerate=sample_rate)
        print(f"Recorded {len(recording)} samples.")
    finally:
        controller.close()







# def wasd_control(kitt):
#         print("Control the car with w (forward), s (backward), a (left), d (right), e (start beacon), r (stop beacon), and q (to exit).")
# 
#         car_speed = 150     # Neutral speed
#         car_steering = 150  # Neutral steering
# 
#         try:
#             while True:
#                 # Read input from the user
#                 command = input("Enter command: ").lower()
# 
#                 # TODO: depending on the command, adjust the car speed, steering 
#             # angle, or start/stop the beacon variable
#                 match command:
#                     case "w":
#                         car_speed = 165
#                         car_steering = 150
#                     case "a":
#                         car_steering = 200
#                     case "s":
#                         car_speed = 135
#                         car_steering = 150
#                     case "d":
#                         car_steering = 100
#                     case "q":               # Quit
#                         break
#                     case "e":
#                         kitt.start_beacon()
#                     case "r":
#                         kitt.stop_beacon()
# 
# 
# 
#                 # Ensure speed and steering values are within valid ranges
#                 car_speed = min(max(car_speed, 135), 165)
#                 car_steering = min(max(car_steering, 100), 200)
# 
#                 # Send the speed and angle to KITT
#                 kitt.set_speed(car_speed)
#                 kitt.set_angle(car_steering)
# 
#         except Exception as e:
#             # Handle any exceptions
#             print(f"An error occurred: {e}")
#         finally:		# arrive here after a "break" in the "try" block
#             # Ensure the car is stopped and serial connection is closed
#             kitt.stop()
#             kitt.close()
# 
