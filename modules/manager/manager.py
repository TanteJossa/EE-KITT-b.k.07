"""Run from the repo root with python -m modules.manager.manager."""

import argparse
import csv
import json
from pathlib import Path
import sys
from tempfile import mkdtemp

import numpy as np

if __package__:
    from ..module3.localization import LocalizationCh2ParabolicFastGridNoCutVectorRefine
    from .controller import Controller
else:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from modules.manager.controller import Controller
    from modules.module3.localization import LocalizationCh2ParabolicFastGridNoCutVectorRefine

'''
here we can change the parameters of the beacon signal, if needed change the repetition count. 
Bit frequency / repetition count = repetition rate 
'''
BEACON_CARRIER_FREQUENCY = 15000 #was 15k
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
    def __init__(self, controller=None, *, mic_positions=None, source_height=35):
        self.controller = controller if controller is not None else create_controller()
        self.mic_positions = mic_positions
        self.source_height = source_height

    def run(self, save_recordings=None, *, on_position=None):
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
                mic_positions=self.mic_positions,
                source_height=self.source_height,
            )

            period = int(round(sample_rate / repetition_rate))
            recordings_dir = None
            if save_recordings is not None:
                save_recordings = Path(save_recordings)
                save_recordings.mkdir(parents=True, exist_ok=True)
                # Give each run its own folder so recording_1.csv can sit alongside
                # earlier runs.
                recordings_dir = Path(mkdtemp(prefix="run_", dir=save_recordings))
                print(f"Saving recordings to {recordings_dir}")

            audio_options = {"samplerate": sample_rate}
            if self.mic_positions is not None:
                audio_options["channels"] = len(localization.mic_positions)
            recordings = self.controller.record_pulses(**audio_options)
            try:
                for recording_index, recording in enumerate(recordings, start=1):
                    if recordings_dir is not None:
                        filename = recordings_dir / f"recording_{recording_index}.csv"
                        with filename.open("w", newline="") as file:
                            writer = csv.writer(file)
                            writer.writerow(["Mic1", "Mic2", "Mic3", "Mic4", "Mic5"])
                            writer.writerows(recording)

                    latest_pulse = recording[-period:]
                    # The recording has one row per sample and one column per mic.
                    # axis=1 takes the loudest mic at each instant.
                    envelope = np.max(np.abs(latest_pulse), axis=1)
                    if envelope.max() < 0.005:
                        print("No pulse detected in the latest recording window.")
                        continue

                    position = localization.locate(recording)
                    if on_position is not None:
                        # Use the recording window to timestamp the dot. Processing can finish a little later.
                        on_position(recording_index * period / sample_rate, position)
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
    parser.add_argument("--mic-positions", type=Path, help="JSON file with microphone coordinates in cm")
    args = parser.parse_args()
    kwargs = {}
    if args.mic_positions is not None:
        try:
            with args.mic_positions.open(encoding="utf-8") as file:
                geometry = json.load(file)
            kwargs["mic_positions"] = geometry["mic_positions"]
            kwargs["source_height"] = geometry.get("source_height", 27)
        except (OSError, ValueError, KeyError, TypeError) as error:
            parser.error(f"Cannot load microphone positions: {error}")
    Manager(**kwargs).run(save_recordings=args.save_recordings)
