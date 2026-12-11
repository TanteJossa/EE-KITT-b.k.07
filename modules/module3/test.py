import json
import os
from pathlib import Path
import sys

import numpy as np
from scipy.io import wavfile

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from modules.module3 import TestBench, localization


if __name__ == "__main__":

    # Run each version on the same recordings so their position errors can be compared.
    localizations = [
        localization.Localization,
        localization.LocalizationCh2,
        localization.LocalizationParabolic,
        localization.LocalizationCh2Parabolic,
        localization.LocalizationCh2ParabolicNoCut,
        localization.LocalizationCh2ParabolicFast,
        localization.LocalizationCh2ParabolicFastGrid,
        localization.LocalizationCh2ParabolicFastGridNoCut,
        localization.LocalizationCh2ParabolicFastGridNoCutVector,
        localization.LocalizationCh2ParabolicFastGridNoCutVectorRefine
    ]

    # Coordinates of the recordings
    record_x = [230, 50, 320, 155, 355, 400, 100]
    record_y = [230, 50, 215, 382, 322, 230, 412]
    
    # Generate filenames based on coordinates
    filenames = []
    for i in range(len(record_x)):
        real_x = record_x[i]
        real_y = record_y[i]
        # print(i, real_x, real_y)
        filenames.append(f"Recordings/record_x{real_x}_y{real_y}.wav")

    # SciPy returns the sample rate separately from the waveform. The localizers need
    # both to turn sample delays into distances.
    Fs, refsignal = wavfile.read("Recordings/refsignal.wav")

    recordings_with_true_positions = []
    for i in range(len(filenames)):
        recordings_with_true_positions.append((filenames[i], (record_x, record_y)))
        
    results = {}

    for localization_class in localizations:
        error_data = TestBench.test_bench(recordings_with_true_positions, localization_class, refsignal, Fs)
        times = TestBench.speed_test(recordings_with_true_positions, localization_class, refsignal, Fs)

        # keep the speed and the errors together per class
        results[localization_class.__name__] = {
            "speed": {
                "runs_s": [round(float(t), 4) for t in times],
                "mean_s": round(float(np.mean(times)), 4),
                "min_s": round(float(np.min(times)), 4),
                "max_s": round(float(np.max(times)), 4)
            },
            "errors": error_data
        }

    os.makedirs("tests/output", exist_ok=True)
    with open("tests/output/results.json", "w") as json_file:
        json.dump(results, json_file, indent=2)

    print("results saved to tests/output/results.json")

  # TODO: also print the true location, and the error
