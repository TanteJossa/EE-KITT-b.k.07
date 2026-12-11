from pathlib import Path
import sys

import numpy as np
from scipy.io import wavfile

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from modules.manager.manager import create_controller


def make_refsignal(duration=3, samplerate=48000, channels=5, output_path=None):
    """Record the car's beacon and save a mono reference WAV for the controller."""
    if duration <= 0 or samplerate <= 0 or channels <= 0:
        raise ValueError("Duration, sample rate, and channel count must be positive.")

    if output_path is None:
        output_path = (
            Path(__file__).resolve().parent.parent / "Recordings" / "refsignal.wav"
        )
    else:
        output_path = Path(output_path)

    controller = create_controller()
    try:
        controller.configure_beacon()
        recording = controller.send_pulse_and_record(
            duration=duration,
            samplerate=samplerate,
            channels=channels,
        )
        if recording.ndim != 2 or recording.shape[0] == 0:
            raise ValueError("Expected a non-empty multi-channel microphone recording.")
        if not np.isfinite(recording).all():
            raise ValueError("The microphone recording contains non-finite samples.")

        # Compare RMS levels over the whole recording when picking a reference mic.
        # Convert to floats before squaring so integer WAV samples cannot overflow.
        # axis=0 leaves one RMS value per mic.
        channel_levels = np.sqrt(np.mean(recording.astype(np.float64) ** 2, axis=0))
        best_channel = int(np.argmax(channel_levels))
        reference_recording = np.asarray(recording[:, best_channel], dtype=np.float32)
        if np.max(np.abs(reference_recording)) < 0.005:
            raise RuntimeError("No beacon signal was detected in the microphone recording.")

        output_path.parent.mkdir(parents=True, exist_ok=True)
        wavfile.write(output_path, samplerate, reference_recording)
        print(f"Reference recording saved to '{output_path}'.")
        return output_path
    finally:
        controller.close()


if __name__ == "__main__":
    make_refsignal()
