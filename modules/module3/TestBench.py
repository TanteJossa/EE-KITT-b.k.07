import time
from scipy.io import wavfile
from .channel_math import ChannelMath
import numpy as np


def test_bench(recordings_with_true_positions, loc_class, refsignal, Fs):
    # loc_class: a localization class with __init__ and locate()

    print("test bench for", loc_class.__name__)
    print(
            f"{'no':>3} | {'window':17} | {'tdoa':45} "
            f"| {'true':17} | {'est':17} | {'error':>6}"
        )
    start_time = time.time()
    err = []
    rows = []

    for i in range(len(recordings_with_true_positions)):
        f, (true_x, true_y) = recordings_with_true_positions[i]
        # SciPy returns (sample rate, samples). The locator already has Fs, so here we
        # take just the multichannel sample array.
        rec = wavfile.read(f)[1]

        # Beacon of the provided recordings: bit 5 kHz, rep count 2500,
        # so the repetition rate is 5000 / 2500 = 2 pulses per second.
        loc = loc_class(refsignal, Fs, 5000, 2500, 2)
        x, y = loc.locate(rec)

        # also take the tdoa vector, to see what the class did
        seg, start, stop = ChannelMath.cut_signals(rec, loc.N_seg)
        tdoa = loc.calculate_tdoas(seg, loc.ref_pulse)

        e = np.sqrt((x - true_x[i])**2 + (y - true_y[i])**2)
        err.append(e)
        # print(x, y, e)
        tdoa_str = np.array2string(np.round(tdoa, 1), max_line_width=10_000)

        print(
            f"{i + 1:>3} | {start:>8} {stop:>8} | {tdoa_str:>45} "
            f"| {true_x[i]:>8} {true_y[i]:>8} | {x:>8} {y:>8} | {round(e, 1):>6}"
        )

        # save everything we want to put in the json file
        rows.append({
            "file": f,
            "true_x": true_x[i],
            "true_y": true_y[i],
            "est_x": float(x),
            "est_y": float(y),
            "error_cm": float(e),
            "tdoa": [round(float(v), 2) for v in tdoa],
            "window_start": int(start),
            "window_stop": int(stop)
        })
    end_time = time.time()
    print(f"Total time: {end_time - start_time:.2f} seconds")
    
    err = np.array(err)
    print("mean error   :", round(np.mean(err), 1), "cm")
    # A single bad recording can pull up the mean. The median shows the middle result.
    print("median error :", round(np.median(err), 1), "cm")
    print("max error    :", round(np.max(err), 1), "cm")
    # Comparing the error array with 25 gives one True or False per recording. NumPy
    # counts each True as one in the sum.
    print("below 25 cm  :", np.sum(err < 25), "of", len(err))
    print("below 50 cm  :", np.sum(err < 50), "of", len(err))
    print("time per recording:", round((end_time - start_time) / len(true_x), 2), "s")

    results = {
        "recordings": rows,
        "mean_cm": float(np.mean(err)),
        "median_cm": float(np.median(err)),
        "max_cm": float(np.max(err)),
        "below_25cm": int(np.sum(err < 25)),
        "below_50cm": int(np.sum(err < 50)),
        "total_time_s": round(end_time - start_time, 3),
        "time_per_recording_s": round((end_time - start_time) / len(true_x), 3)
    }

    return results


def speed_test(recordings_with_true_positions, loc_class, refsignal, Fs, runs=5):
    # speed test: time locate() a few times on one recording
    print("speed test for", loc_class.__name__)

    f = recordings_with_true_positions[0][0]
    rec = wavfile.read(f)[1]

    times = []
    for r in range(runs):
        # make a new object every run, the setup time is not counted
        loc = loc_class(refsignal, Fs, 5000, 2500, 2)
        t0 = time.perf_counter()
        x, y = loc.locate(rec)
        t1 = time.perf_counter()
        times.append(t1 - t0)
        print(f"run {r + 1}: {round(t1 - t0, 4)} s")

    times = np.array(times)
    print("mean time :", round(np.mean(times), 4), "s")
    print("min time  :", round(np.min(times), 4), "s")
    print("max time  :", round(np.max(times), 4), "s")

    return times
