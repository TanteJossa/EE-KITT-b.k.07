"""Provide a timed replay or positions from the connected microphone array."""

from collections import deque
from threading import Lock


class PositionTrack:
    def __init__(self):
        # Only the most recent dots are sent to the browser on each update.
        self.points = deque(maxlen=150)
        self.lock = Lock()
        self.message = "Waiting for a pulse"
        # print(self.points.maxlen, self.message)

    def append(self, seconds, position):
        with self.lock:
            # print(seconds, position)
            self.points.append([round(seconds, 3), *map(float, position)])
            # print(len(self.points), self.points[-1])

    def snapshot(self):
        with self.lock:
            # Copy the deque while holding the lock so the HTTP reply gets one
            # consistent list, even if a new fix arrives.
            return {"points": list(self.points), "message": self.message}


def recording_track():
    """Replay the 2 Hz beacon used in the original center-field recording."""
    from pathlib import Path
    import numpy as np
    from scipy.io import wavfile

    from ..module2.recording import load_reference_signal
    from ..module3.localization import LocalizationCh2ParabolicFastGridNoCutVectorRefine

    rate, reference = load_reference_signal(5000, 2500)
    # print(rate, reference.shape)
    path = Path(__file__).resolve().parents[2] / "Recordings" / "record_x230_y230.wav"
    recording_rate, samples = wavfile.read(path)
    # print(rate, recording_rate, samples.shape)
    if rate != recording_rate:
        raise ValueError("Recording and reference must have the same sample rate.")
    finder = LocalizationCh2ParabolicFastGridNoCutVectorRefine(
        reference, rate, 5000, 2500, 2, source_height=25
    )
    track = PositionTrack()
    period = finder.N_seg
    # print(period, period/rate)

    # Step through the WAV one beacon period at a time, just like live capture.
    for end in range(period, len(samples) + 1, period):
        # Look at a single window at a time in the replay.
        # if end != period:
        #     continue
        window = samples[end-period:end]
        # print(end, period, window.shape)
        if np.max(np.abs(window)) >= 0.005:
            # end counts samples from the start of the WAV. Dividing by the rate gives
            # the replay time in seconds.
            track.append(end / rate, finder.locate(window))
            # print(end/rate, len(track.points))
    return track.snapshot()["points"]
