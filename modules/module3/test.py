import json
import os

import Localizations
import numpy as np
from scipy.io import wavfile
import TestBench


if __name__ == "__main__":

    localizations = [
        Localizations.Localization,
        Localizations.LocalizationCh2,
        Localizations.LocalizationParabolic,
        Localizations.LocalizationCh2Parabolic,
        Localizations.LocalizationCh2ParabolicNoCut,
        Localizations.LocalizationCh2ParabolicFast,
        Localizations.LocalizationCh2ParabolicFastGrid,
        Localizations.LocalizationCh2ParabolicFastGridNoCut,
        Localizations.LocalizationCh2ParabolicFastGridNoCutVector,
        Localizations.LocalizationCh2ParabolicFastGridNoCutVectorRefine
    ]

    # Coordinates of the recordings
    record_x = [230, 50, 320, 155, 355, 400, 100]
    record_y = [230, 50, 215, 382, 322, 230, 412]
    
    # Generate filenames based on coordinates
    filenames = []
    for i in range(len(record_x)):
        real_x = record_x[i]
        real_y = record_y[i]
        filenames.append(f"Recordings/record_x{real_x}_y{real_y}.wav")

    Fs, refsignal = wavfile.read("Recordings/refsignal.wav")

    recordings_with_true_positions = []
    for i in range(len(filenames)):
        recordings_with_true_positions.append((filenames[i], (record_x, record_y)))
        
    results = {}

    for localization in localizations:
        error_data = TestBench.test_bench(recordings_with_true_positions, localization, refsignal, Fs)
        times = TestBench.speed_test(recordings_with_true_positions, localization, refsignal, Fs)

        # keep the speed and the errors together per class
        results[localization.__name__] = {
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
