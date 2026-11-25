import time
from scipy.io import wavfile
from ChannelMath import ChannelMath
import numpy as np


def test_bench(recordings_with_true_positions, loc_class, refsignal, Fs):
    # loc_class: a localization class with __init__ and locate()

    print("test bench for", loc_class.__name__)
    print(
            f"{'no':>3} | {'window':17} | {'tdoa':45} "
            f"| {'true':17} | {'est':17} | {'error':>6}"
        )
    start_time = time.time()
    est_x = []
    est_y = []
    err = []

    for i in range(len(recordings_with_true_positions)):
        f, (true_x, true_y) = recordings_with_true_positions[i]
        rec = wavfile.read(f)[1]

        # Beacon of the provided recordings: bit 5 kHz, rep count 2500,
        # so the repetition rate is 5000 / 2500 = 2 pulses per second.
        loc = loc_class(refsignal, Fs, 5000, 2500, 2)
        x, y = loc.locate(rec)

        # also take the tdoa vector, to see what the class did
        seg, start, stop = ChannelMath.cut_signals(rec, loc.N_seg)
        tdoa = loc.calculate_tdoas(seg, loc.ref_pulse)

        e = np.sqrt((x - true_x[i])**2 + (y - true_y[i])**2)
        est_x.append(x)
        est_y.append(y)
        err.append(e)
        tdoa_str = np.array2string(np.round(tdoa, 1), max_line_width=10_000)

        print(
            f"{i + 1:>3} | {start:>8} {stop:>8} | {tdoa_str:>45} "
            f"| {true_x[i]:>8} {true_y[i]:>8} | {x:>8} {y:>8} | {round(e, 1):>6}"
        )
    end_time = time.time()
    print(f"Total time: {end_time - start_time:.2f} seconds")
    
    err = np.array(err)
    print("mean error   :", round(np.mean(err), 1), "cm")
    print("median error :", round(np.median(err), 1), "cm")
    print("max error    :", round(np.max(err), 1), "cm")
    print("below 25 cm  :", np.sum(err < 25), "of", len(err))
    print("below 50 cm  :", np.sum(err < 50), "of", len(err))
    print("time per recording:", round((end_time - start_time) / len(true_x), 2), "s")


    return est_x, est_y, err
