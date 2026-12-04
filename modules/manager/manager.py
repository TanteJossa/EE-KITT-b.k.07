"""Run from the repo root with python -m modules.manager.manager."""

import argparse
import csv
from pathlib import Path
from tempfile import mkdtemp

import numpy as np

from ..module3.localization import LocalizationCh2ParabolicFastGridNoCutVectorRefine
from .controller import Controller

'''
here we can change the parameters of the beacon signal, if needed change the repetition count. 
Bit frequency / repetition count = repetition rate 
'''
BEACON_CARRIER_FREQUENCY = 15000
BEACON_BIT_FREQUENCY = 3000
BEACON_REPETITION_COUNT = 600
BEACON_CODE = 100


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

    def run(self, save_recordings=None):
        """Localize each recorded window and optionally save it to CSV."""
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
            recordings_dir = None
            if save_recordings is not None:
                save_recordings = Path(save_recordings)
                save_recordings.mkdir(parents=True, exist_ok=True)
                recordings_dir = Path(mkdtemp(prefix="run_", dir=save_recordings))
                print(f"Saving recordings to {recordings_dir}")

            recordings = self.controller.record_pulses(samplerate=sample_rate)
            try:
                for recording_index, recording in enumerate(recordings, start=1):
                    if recordings_dir is not None:
                        filename = recordings_dir / f"recording_{recording_index}.csv"
                        with filename.open("w", newline="") as file:
                            writer = csv.writer(file)
                            writer.writerow(["Mic1", "Mic2", "Mic3", "Mic4", "Mic5"])
                            writer.writerows(recording)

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
    parser = argparse.ArgumentParser(description="Record and localize KITT's beacon.")
    parser.add_argument("--save-recordings", type=Path, help="Folder for the recorded CSV files")
    args = parser.parse_args()
    Manager().run(save_recordings=args.save_recordings)
