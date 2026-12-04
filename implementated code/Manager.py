import csv
import sys
from pathlib import Path
import time
import os


import numpy as np


MODULE3_PATH = Path(__file__).resolve().parent / "module3"
if str(MODULE3_PATH) not in sys.path:
    sys.path.insert(0, str(MODULE3_PATH))

from Localizations import LocalizationCh2ParabolicFastGridNoCutVectorRefine
'''
here we can change the parameters of the beacon signal, if needed change the repetition count. 
Bit frequency / repetition count = repetition rate 
'''
BEACON_CARRIER_FREQUENCY = 15000
BEACON_BIT_FREQUENCY = 3000
BEACON_REPETITION_COUNT = 600
BEACON_CODE = 100

if __package__:
    from .Controller import Controller
else: 
    from Controller import Controller


def create_controller():
    return Controller(
        beacon_carrier_frequency=BEACON_CARRIER_FREQUENCY,
        beacon_bit_frequency=BEACON_BIT_FREQUENCY,
        beacon_repetition_count=BEACON_REPETITION_COUNT,
        beacon_code=BEACON_CODE,
    )


class Manager:
    def __init__(self, controller=None):
        self.controller = controller if controller is not None else create_controller()

    def run(self):
        """Record a one-second window and localize it repeatedly until interrupted."""
        try:
            sample_rate, reference_signal = self.controller.make_refsignal()
            bit_frequency = BEACON_BIT_FREQUENCY
            repetition_count = BEACON_REPETITION_COUNT
            repetition_rate = bit_frequency / repetition_count
            localization = LocalizationCh2ParabolicFastGridNoCutVectorRefine(
                reference_signal,
                sample_rate,
                bitfreq=bit_frequency,
                repcount=repetition_count,
                reprate=repetition_rate,
            ) 

            period = int(round(sample_rate / repetition_rate))
            recordings = self.controller.record_pulses(samplerate=sample_rate)
            recordings_dir = Path(__file__).resolve().parent / "MyRecordings"
            recordings_dir.mkdir(parents=True, exist_ok=True)
            recording_index = 1

            try:
                for recording in recordings:
                    filename = recordings_dir / f"recording_{recording_index}.csv"
                    with filename.open("w", newline="") as file:
                        writer = csv.writer(file)
                        writer.writerow(["Mic1", "Mic2", "Mic3", "Mic4", "Mic5"])
                        writer.writerows(recording)
                    recording_index += 1

                    latest_pulse = recording[-period:]
                    envelope = np.max(np.abs(latest_pulse), axis=1)
                    if envelope.max() < 0.005:
                        print("No pulse detected in the latest recording window.")
                        continue

                    position = localization.locate(recording)
                    print(
                        f"Position: x={position[0]:.1f} cm, "
                        f"y={position[1]:.1f} cm"
                    )
            finally:
                recordings.close()
        finally:
            self.controller.close()


if __name__ == "__main__":
    Manager().run()