"""Fit all five microphones using Willem's four known car positions."""

import argparse
from pathlib import Path

import numpy as np

from ..manager.manager import BEACON_BIT_FREQUENCY, BEACON_REPETITION_COUNT
from ..module2.recording import load_reference_signal
from .calibrate_mics import (
    SPEAKER_HEIGHT, WILLEM_DIR, estimate_microphones, measure_pulses, read_recording,
)
from .localization import (
    M_loc, LocalizationCh2ParabolicFast, LocalizationCh2ParabolicFastGridNoCutVectorRefine,
)


FIT_POSITIONS = ((230, 230), (416, 400), (47, 380), (63, 77))


def run_example():
    rate, reference = load_reference_signal(BEACON_BIT_FREQUENCY, BEACON_REPETITION_COUNT)
    beacon = (reference, rate, BEACON_BIT_FREQUENCY, BEACON_REPETITION_COUNT,
              BEACON_BIT_FREQUENCY / BEACON_REPETITION_COUNT)
    finder = LocalizationCh2ParabolicFast(*beacon)
    delays = []
    for x, y in FIT_POSITIONS:
        samples = read_recording(WILLEM_DIR / f"recording_{x}-{y}.csv")
        delays.append(measure_pulses(samples, finder))

    microphones, rms = estimate_microphones(FIT_POSITIONS, delays, rate)
    errors = []
    # Use the same recordings twice so the only change in this comparison is the mic layout.
    for layout in (M_loc, microphones):
        localizer = LocalizationCh2ParabolicFastGridNoCutVectorRefine(
            *beacon, mic_positions=layout, source_height=SPEAKER_HEIGHT,
        )
        estimates = np.array([localizer.compare_tdoas(row) for row in delays])
        # Each row holds one recording's x and y error in cm. Taking the norm across
        # that row gives the distance from the known car position.
        errors.append(np.linalg.norm(estimates - FIT_POSITIONS, axis=1))
    # print(rms, errors)
    return microphones, rms, np.asarray(errors)


def render_offsets(folder, microphones):
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(6, 4), layout="constrained")
    nominal = M_loc[:, :2]
    fitted = microphones[:, :2]
    ax.plot([0,460,460,0,0], [0,0,460,460,0], "--", color="0.7", lw=1)
    ax.scatter(*nominal.T, facecolors="white", edgecolors="#14568b", label="Preset microphone")
    ax.scatter(*fitted.T, marker="D", s=24, color="#b34219", label="Fitted microphone")
    ax.scatter(*np.asarray(FIT_POSITIONS).T, marker="+", color="black", label="Known car position")
    for number, (start, end) in enumerate(zip(nominal, fitted), 1):
        ax.annotate("", xy=end, xytext=start, arrowprops=dict(arrowstyle="->", color="0.3"))
        ax.annotate(f"M{number}", end, xytext=(5, 5), textcoords="offset points")
    ax.set(xlabel="x [cm]", ylabel="y [cm]", aspect="equal", xlim=(-45, 505), ylim=(-35, 505))
    ax.legend(loc="center left", bbox_to_anchor=(1, 0.5), frameon=False)
    folder.mkdir(parents=True, exist_ok=True)
    fig.savefig(folder / "mic_offsets.pdf")
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--figures", type=Path)
    args = parser.parse_args()
    microphones, rms, errors = run_example()
    print("Fitted xyz [cm]:", np.round(microphones, 1))
    print("Horizontal offsets [cm]:", np.round(np.linalg.norm((microphones - M_loc)[:, :2], axis=1), 1))
    print("TDOA RMS by channel [samples]:", np.round(rms, 1))
    print("Nominal and fitted car errors on calibration points [cm]:", np.round(errors, 1))
    print("Mean errors [cm]:", np.round(errors.mean(axis=1), 1))
    if args.figures:
        render_offsets(args.figures, microphones)


if __name__ == "__main__":
    main()
