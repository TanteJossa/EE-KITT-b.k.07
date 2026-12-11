"""Estimate microphone coordinates from TDOAs at known car positions."""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.optimize import least_squares

from ..module2.recording import load_reference_signal
from .grid import relative_delays, search_position, travel_samples
from .localization import (
    LocalizationCh2ParabolicFast,
    LocalizationCh2ParabolicFastGridNoCutVectorRefine,
    M_loc,
)


SPEAKER_HEIGHT = 27
MIC_BOUNDS = ((-50, 510), (-50, 510), (SPEAKER_HEIGHT, 200))
WILLEM_DIR = Path(__file__).resolve().parents[2] / "Recordings" / "willem"


def anchored_arrivals(car_positions, tdoas, sample_rate, reference_mic):
    """Recover travel times in samples using the known position of Mic 1."""
    anchor_arrivals = travel_samples(car_positions, np.asarray(reference_mic)[None, :], sample_rate)
    return anchor_arrivals + tdoas


def estimate_microphones(car_xy, tdoas, sample_rate, reference_mic=None):
    """Use simultaneous channel delays relative to Mic 1, in samples."""
    car_xy = np.asarray(car_xy, dtype=float)
    tdoas = np.asarray(tdoas, dtype=float)
    minimum = 4 if reference_mic is None else 3
    if car_xy.ndim != 2 or car_xy.shape[1] != 2 or len(car_xy) < minimum:
        raise ValueError(f"Enter at least {minimum} different car positions as x y in cm.")
    if not np.isfinite(car_xy).all() or np.any((car_xy < 0) | (car_xy > 460)):
        raise ValueError("Car positions must be inside the 460 × 460 cm field.")
    if len(np.unique(car_xy, axis=0)) < minimum or np.linalg.matrix_rank(car_xy - car_xy[0]) < 2:
        raise ValueError("Use different positions spread across the field, away from a single line.")
    if tdoas.shape != (len(car_xy), len(M_loc)) or not np.isfinite(tdoas).all():
        raise ValueError("Each car position needs five finite channel delays.")
    if not np.allclose(tdoas[:, 0], 0):
        raise ValueError("Channel delays must be relative to Mic 1.")

    car_positions = np.column_stack((car_xy, np.full(len(car_xy), SPEAKER_HEIGHT)))
    anchor = M_loc[0].astype(float) if reference_mic is None else np.asarray(reference_mic, dtype=float)
    if anchor.shape != (3,) or not np.isfinite(anchor).all():
        raise ValueError("Enter Mic 1 as three finite coordinates in cm.")

    # Undo the subtraction of Mic 1 using its path from each known car point.
    # In the reversed problem the car positions act as the anchors.
    channel_arrivals = anchored_arrivals(car_positions, tdoas, sample_rate, anchor)
    mic_positions = [anchor]
    for channel in range(1, tdoas.shape[1]):
        arrivals = channel_arrivals[:, channel]
        grid_position = search_position(
            -arrivals, car_positions, sample_rate, MIC_BOUNDS, negative=True, relative=False,
        )
        x, y, z = grid_position
        refined = least_squares(
            lambda position: travel_samples(position, car_positions, sample_rate) - arrivals,
            (x, y, max(z, SPEAKER_HEIGHT + 1)), bounds=np.asarray(MIC_BOUNDS).T,
        )
        mic_positions.append(refined.x)
    mic_positions = np.asarray(mic_positions, dtype=float)

    def errors(positions):
        estimated = relative_delays(travel_samples(car_positions, positions, sample_rate))
        return (estimated - tdoas)[:, 1:]

    if reference_mic is None:
        # With no measured mic, fit the common reference at the same time.
        # All speakers are in one plane. Fit squared height above it so the
        # range derivative stays useful when a mic lands on that plane.
        bounds = np.asarray(MIC_BOUNDS, dtype=float).T.copy()
        # The solver works with squared height above the speaker plane, so the vertical
        # limits need the same conversion as the starting guess.
        bounds[:, 2] = (bounds[:, 2] - SPEAKER_HEIGHT) ** 2
        initial = mic_positions.copy()
        initial[:, 2] = (initial[:, 2] - SPEAKER_HEIGHT) ** 2

        def unpack(coordinates):
            positions = coordinates.reshape(-1, 3).copy()
            positions[:, 2] = SPEAKER_HEIGHT + np.sqrt(positions[:, 2])
            return positions

        # SciPy takes one flat vector for the unknowns. unpack turns it back into one
        # xyz row per mic; ravel gives the solver one list of timing errors.
        result = least_squares(
            lambda coordinates: errors(unpack(coordinates)).ravel(),
            initial.ravel(), bounds=np.tile(bounds, (1, len(M_loc))), x_scale="jac",
        )
        if not result.success or np.linalg.matrix_rank(result.jac) < result.x.size:
            raise ValueError("The fit could not resolve every mic. Add more positions or measure Mic 1.")
        mic_positions = unpack(result.x)

    rms_samples = np.sqrt(np.mean(errors(mic_positions) ** 2, axis=0))
    # print(mic_positions, rms_samples)
    return mic_positions, rms_samples


def read_recording(path):
    with Path(path).open(encoding="utf-8-sig") as file:
        if file.readline().strip() != "Mic1,Mic2,Mic3,Mic4,Mic5":
            raise ValueError(f"{path} must have columns Mic1 through Mic5, in order.")
        recording = np.loadtxt(file, delimiter=",", ndmin=2)
    if recording.shape[1] != len(M_loc) or not np.isfinite(recording).all():
        raise ValueError(f"{path} must contain finite samples for all five microphones.")
    return recording


def measure_pulses(recording, localizer, *, two_pulses=False):
    """Compare a matching pair of beacon periods when recording live."""
    period = localizer.N_seg
    measurements = []
    for start in range(0, len(recording) - period + 1, period):
        window = recording[start:start + period]
        if np.min(np.max(np.abs(window), axis=0)) < 0.005:
            continue
        measurements.append(localizer.calculate_tdoas(window, localizer.ref_pulse))

    if not two_pulses and measurements:
        return measurements[-1]
    # A big difference between two pulses at the same spot is a reason to try another pair.
    for first, second in zip(measurements, measurements[1:]):
        if np.max(np.abs(second - first)) <= 8:
            return (first + second) / 2
    raise ValueError("Could not find usable beacon pulses on all five channels. Try the capture again.")


def live_measurements(localizer, minimum):
    from ..manager.manager import create_controller

    controller = create_controller()
    positions, delays = [], []
    try:
        controller.configure_beacon()
        while True:
            entry = input(f"Car x y in cm ({len(positions)} captured, Enter to finish): ").strip()
            if not entry:
                if len(positions) >= minimum:
                    return positions, delays
                print(f"Capture at least {minimum} different positions first.")
                continue
            try:
                x, y = map(float, entry.split())
                if not (0 <= x <= 460 and 0 <= y <= 460) or (x, y) in positions:
                    raise ValueError("Choose a new x y position inside the field.")
                recording = controller.send_pulse_and_record(duration=1, samplerate=localizer.Fs)
                measured = measure_pulses(recording, localizer, two_pulses=True)
            except ValueError as error:
                print(error)
                continue
            positions.append((x, y))
            delays.append(measured)
    finally:
        controller.close()


def main():
    from ..manager.manager import BEACON_BIT_FREQUENCY, BEACON_REPETITION_COUNT

    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--live", action="store_true", help="Capture two agreeing pulses at each entered position")
    mode.add_argument("--willem", action="store_true", help="Fit the four imported CSVs")
    mode.add_argument("--capture", nargs=3, action="append", metavar=("X", "Y", "CSV"))
    parser.add_argument("--reference-mic", nargs=3, type=float, metavar=("X", "Y", "Z"), help="Measured Mic 1 position in cm")
    parser.add_argument("--check", nargs=3, action="append", default=[], metavar=("X", "Y", "CSV"), help="Check a separate known recording")
    parser.add_argument("--output", type=Path, help="Save positions for the manager as a new JSON file")
    args = parser.parse_args()

    bit_frequency = BEACON_BIT_FREQUENCY
    repetition_count = BEACON_REPETITION_COUNT
    sample_rate, reference = load_reference_signal(bit_frequency, repetition_count)
    beacon = (reference, sample_rate, bit_frequency, repetition_count, bit_frequency / repetition_count)
    localizer = LocalizationCh2ParabolicFast(*beacon)
    minimum = 4 if args.reference_mic is None else 3
    try:
        if args.live:
            car_xy, delays = live_measurements(localizer, minimum)
            fit_paths = set()
        else:
            captures = args.capture
            if args.willem:
                captures = [(*path.stem.split("_")[1].split("-"), path) for path in sorted(WILLEM_DIR.glob("recording_*.csv"))]
            car_xy = [(float(x), float(y)) for x, y, _ in captures]
            fit_paths = {Path(path).resolve() for _, _, path in captures}
            delays = [measure_pulses(read_recording(path), localizer) for _, _, path in captures]

        positions, rms = estimate_microphones(car_xy, delays, sample_rate, args.reference_mic)
        for channel, (x, y, z) in enumerate(positions, 1):
            print(f"Mic {channel}: x={x:.1f}, y={y:.1f}, z={z:.1f} cm")
        print("Fit RMS (Mic 2-5, samples):", np.round(rms, 2))
        if np.any(np.isclose(positions, np.asarray(MIC_BOUNDS).T[0], atol=0.1)) or np.any(
            np.isclose(positions, np.asarray(MIC_BOUNDS).T[1], atol=0.1)
        ):
            print("Some estimates hit a search limit. Check with more positions before using them.")

        if args.check:
            nominal = LocalizationCh2ParabolicFastGridNoCutVectorRefine(*beacon, source_height=SPEAKER_HEIGHT)
            calibrated = LocalizationCh2ParabolicFastGridNoCutVectorRefine(
                *beacon, mic_positions=positions, source_height=SPEAKER_HEIGHT,
            )
            for x, y, path in args.check:
                if Path(path).resolve() in fit_paths:
                    raise ValueError("Use a separate recording for accuracy checks.")
                expected = np.array([float(x), float(y)])
                measured = measure_pulses(read_recording(path), localizer)
                before = np.linalg.norm(nominal.compare_tdoas(measured) - expected)
                after = np.linalg.norm(calibrated.compare_tdoas(measured) - expected)
                print(f"{path}: nominal error {before:.1f} cm, calibrated error {after:.1f} cm")

        if args.output is not None:
            with args.output.open("x", encoding="utf-8") as file:
                json.dump({"mic_positions": positions.tolist(), "source_height": SPEAKER_HEIGHT}, file, indent=2)
                file.write("\n")
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
