from pathlib import Path
from queue import Empty, Full, Queue
from threading import Event

import numpy as np
from scipy.io import wavfile
import sounddevice


def load_reference_signal(bit_frequency, repetition_count):
    """Load one period of the beacon reference signal from the saved WAV."""
    reference_path = Path(__file__).resolve().parents[2] / "Recordings" / "refsignal.wav"
    sample_rate, signal = wavfile.read(reference_path)
    if signal.ndim != 1:
        raise ValueError(f"Expected a mono reference signal in '{reference_path}'.")

    period = sample_rate * repetition_count // bit_frequency
    frame_size = sample_rate // 1000
    if frame_size == 0:
        raise ValueError(f"Sample rate {sample_rate} is too low to find the reference pulse.")

    usable_length = len(signal) // frame_size * frame_size
    if usable_length == 0:
        raise ValueError("Reference signal is too short to contain a pulse.")
    # Each row covers one millisecond. Taking RMS across the row leaves one loudness
    # value per millisecond for finding the pulse.
    frames = signal[:usable_length].astype(np.float64).reshape(-1, frame_size)
    levels = np.sqrt(np.mean(frames ** 2, axis=1))
    active = np.flatnonzero(levels > levels.max() * 0.1)
    if active.size == 0:
        raise ValueError("No active pulse was found in the reference signal.")

    # active holds frame numbers. A jump bigger than one means there was a quiet frame
    # between two stretches of sound.
    gaps = np.flatnonzero(np.diff(active) > 1)
    pulse_start = active[0] * frame_size
    pulse_end = (active[gaps[0]] + 1 if gaps.size else active[-1] + 1) * frame_size
    pulse = signal[pulse_start:pulse_end]
    if len(pulse) > period:
        raise ValueError(
            f"Reference pulse ({len(pulse)} samples) exceeds its period ({period} samples)."
        )
    reference_signal = np.pad(pulse, (0, period - len(pulse)))

    return sample_rate, reference_signal


def send_pulse_and_record(
    kitt,
    device,
    duration=3,
    samplerate=48000,
    channels=5,
):
    """Record a finite microphone window while the beacon is transmitting."""
    if duration <= 0 or samplerate <= 0 or channels <= 0:
        raise ValueError("Duration, sample rate, and channel count must be positive.")

    frame_count = int(duration * samplerate) + samplerate
    with sounddevice.InputStream(
        samplerate=samplerate,
        channels=channels,
        device=device,
    ) as stream:
        stream.read(1)
        try:
            kitt.start_beacon()
            recording, _ = stream.read(frame_count)
        finally:
            kitt.stop_beacon()

    return recording


def record_pulses(kitt, device, samplerate=48000, channels=5, *,
                  transmit=True, ready=None, stop=None):
    """Yield one recorded beacon period at a time, optionally just listening."""
    if samplerate <= 0 or channels <= 0:
        raise ValueError("Sample rate and channel count must be positive.")
    if kitt.BEACON_BIT_FREQUENCY <= 0 or kitt.BEACON_REPETITION_COUNT <= 0:
        raise ValueError("Beacon frequencies and repetition count must be positive.")

    repetition_rate = kitt.BEACON_BIT_FREQUENCY / kitt.BEACON_REPETITION_COUNT
    frames_per_pulse = int(round(samplerate / repetition_rate))
    if frames_per_pulse <= 0:
        raise ValueError("Sample rate is too low to record a beacon period.")
    pulse_queue = Queue(maxsize=10)
    capture_enabled = Event()
    stream_error = Event()

    def capture_callback(indata, _frames, _time_info, status):
        if status:
            stream_error.set()
            raise sounddevice.CallbackAbort
        if capture_enabled.is_set():
            try:
                # Copy this block before the audio driver reuses its buffer for the next pulse.
                pulse_queue.put_nowait(indata.copy())
            except Full:
                stream_error.set()
                raise sounddevice.CallbackAbort

    with sounddevice.InputStream(
        samplerate=samplerate,
        channels=channels,
        device=device,
        blocksize=frames_per_pulse,
        callback=capture_callback,
    ) as stream:
        if stream_error.is_set() or not stream.active:
            raise RuntimeError("Audio input stream failed to start.")
        try:
            capture_enabled.set()
            if transmit:
                kitt.start_beacon()
            if ready is not None:
                ready.set()
            while stop is None or not stop.is_set():
                try:
                    yield pulse_queue.get(timeout=0.1)
                except Empty:
                    if stream_error.is_set() or not stream.active:
                        raise RuntimeError(
                            "Audio stream stopped; recording could not keep up."
                        )
        finally:
            if transmit:
                kitt.stop_beacon()
