from serial.tools import list_ports
import sounddevice

from ..module1.kitt import KITT
from ..module2 import recording


class Controller(KITT):
    def __init__(
        self,
        beacon_carrier_frequency,
        beacon_bit_frequency,
        beacon_repetition_count,
        beacon_code,
    ):
        available_ports = list_ports.comports()
        if available_ports:
            print("Available serial ports:")
            for available_port in available_ports:
                print(f"  {available_port.device}: {available_port.description}")
        else:
            print("No serial ports detected.")

        print("Enter the comport that is in use for the KITT:")
        comportnumber = input()
        # The prompt asks for the number; pyserial expects the full device name, such
        # as COM4.
        comport = f'COM{comportnumber}'
        super().__init__(
            comport,
            beacon_carrier_frequency,
            beacon_bit_frequency,
            beacon_repetition_count,
            beacon_code,
        )

        #select the device for sounddevice
        print(sounddevice.query_devices())
        print("Enter the device number for sounddevice:")
        device_number = int(input())
        # Remember the audio input here so each new capture uses the same array.
        self.device = device_number

    def make_refsignal(self):
        sample_rate, reference_signal = recording.load_reference_signal(
            self.BEACON_BIT_FREQUENCY, self.BEACON_REPETITION_COUNT
        )
        self.configure_beacon()
        return sample_rate, reference_signal

    def send_pulse_and_record(
        self,
        duration=3,
        samplerate=48000,
        channels=5,
        device=None,
    ):
        if device is None:
            device = self.device
        return recording.send_pulse_and_record(self, device, duration, samplerate, channels)

    def record_pulses(self, samplerate=48000, channels=5, device=None):
        if device is None:
            device = self.device
        yield from recording.record_pulses(self, device, samplerate, channels)


if __name__ == "__main__":
    from .manager import create_controller

    controller = create_controller()
    try:
        sample_rate, _ = controller.make_refsignal()
        samples = controller.send_pulse_and_record(samplerate=sample_rate)
        print(f"Recorded {len(samples)} samples.")
    finally:
        controller.close()
