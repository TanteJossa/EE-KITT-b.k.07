import sys
from pathlib import Path

import numpy as np


MODULE3_PATH = Path(__file__).resolve().parent / "module3"
if str(MODULE3_PATH) not in sys.path:
    sys.path.insert(0, str(MODULE3_PATH))

from Localizations import LocalizationCh2ParabolicFastGridNoCutVectorRefine

if __package__:
    from .Controller import Controller
else:
    from Controller import Controller


class Manager:
    def __init__(self, controller=None):
        self.controller = controller if controller is not None else Controller()

    def run(self):
        """Record a one-second window and localize it repeatedly until interrupted."""
        try:
            sample_rate, reference_signal = self.controller.make_refsignal()
            bit_frequency = self.controller.BEACON_BIT_FREQUENCY
            repetition_count = self.controller.BEACON_REPETITION_COUNT
            repetition_rate = bit_frequency / repetition_count
            localization = LocalizationCh2ParabolicFastGridNoCutVectorRefine(
                reference_signal,
                sample_rate,
                bitfreq=bit_frequency,
                repcount=repetition_count,
                reprate=repetition_rate,
            )

            period = int(round(sample_rate / repetition_rate))
            while True:
                recording = self.controller.send_pulse_and_record(
                    duration=1,
                    samplerate=sample_rate,
                )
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
            self.controller.close()


if __name__ == "__main__":
    Manager().run()