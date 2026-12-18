"""Provide a timed replay or positions from the connected microphone array."""

from collections import deque
from threading import Lock
from time import monotonic


class PositionTrack:
    def __init__(self):
        # Keep last 150 dots for the board.
        self.points = deque(maxlen=150)
        self.lock = Lock()
        self.latest_at = None
        self.diagnostics = {}
        self.message = "Waiting for a pulse"
        # print(self.points.maxlen, self.message)

    def append(self, seconds, position, diagnostics=None):
        with self.lock:
            if diagnostics is not None:
                self.diagnostics = diagnostics
                self.message = diagnostics["message"]
            if position is None:
                return  # Keep the last good fix and its original timestamp.
            self.latest_at = monotonic()
            self.points.append([round(seconds, 3), *map(float, position)])
            # print(len(self.points), self.points[-1])

    def snapshot(self):
        with self.lock:
            # Lock -> copy points before the next fix.
            age = monotonic() - self.latest_at if self.points else None
            return {"points": list(self.points), "message": self.message, "age_s": age,
                    "diagnostics": self.diagnostics}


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

    # WAV -> one beacon period per window
    for end in range(period, len(samples) + 1, period):
        # First window only
        # if end != period:
        #     continue
        window = samples[end-period:end]
        # print(end, period, window.shape)
        if np.max(np.abs(window)) >= 0.005:
            # Sample index / rate -> replay seconds
            track.append(end / rate, finder.locate(window))
            # print(end/rate, len(track.points))
    return track.snapshot()["points"]
