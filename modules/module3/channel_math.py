import numpy as np
from scipy.fft import fft, ifft
import scipy.signal

class ChannelMath:
  def __init__(self):
    pass

  def ch3(x, y, Lhat=None, epsi=0.1):

    # Make both inputs one-dimensional
    x = np.asarray(x).ravel()
    y = np.asarray(y).ravel()

    # Zero padding to equal length
    if len(x) < len(y):
        x = np.pad(x, (0, len(y) - len(x)))
    elif len(y) < len(x):
        y = np.pad(y, (0, len(x) - len(y)))

    # FFTs to find X[k] and Y[k]
    X = fft(x)
    Y = fft(y)

    # Computation of H[k]
    with np.errstate(divide='ignore', invalid='ignore'):
        H = Y / X

    # Set H[k]=0 where |X[k]| is smaller than a threshold
    # A frequency barely present in the reference gives a huge, noisy ratio. Mask those
    # bins before converting back to time.
    ii = np.absolute(X) < epsi * max(np.absolute(X))
    H[ii] = 0

    # IFFT to find h[n]
    h = np.real(ifft(H))

    # Truncation to length Lhat (optional)
    h = h[:Lhat]

    return h  

  def ch2(x,y,Lhat=None):
    # length of x
    Nx = len(x)

    ## Efficient implementation using a convolution
    # Flipping the reference makes the peak show where the recorded pulse lines up with it.
    hhat = np.convolve(y, x[::-1], mode='full')
    # Do not skip the first Nx-1 samples. The delay can be negative.
    hhat = hhat[:Lhat] # truncate to length Lhat

    # scaling: hhat to h
    alpha = np.sum(x ** 2) # your code here   # scaling
    h = hhat / alpha # your code here
    return h

  def find_interval(Y, N_seg=24000):
    # Use find_peaks on the envelope of the signal
    peaks, _ = scipy.signal.find_peaks(np.abs(Y), height=0.5 * np.max(np.abs(Y)),
                                       distance=max(1, int(N_seg)))
    # Keep only the peaks with a complete pulse inside the recording
    # A peak near the end can be loud but still leave too few samples to take a full
    # beacon period.
    complete = peaks[peaks + N_seg <= len(Y)]
    latest_peak = complete[-1] if complete.size > 0 else (peaks[-1] if peaks.size > 0 else int(np.argmax(np.abs(Y))))
    N_LOS = 50  # Maximum line-of-sight delay, in samples
    start = max(0, int(latest_peak) - N_LOS)
    stop = int(latest_peak) + N_seg

    return (start, stop)

  
  def cut_signals(signals, N_seg=24000):
    # Use the channel with the largest amplitude to select the pulse
    m = int(np.argmax(np.max(np.abs(signals), axis=0)))
    # Only search the last pulse period, so we keep the most recent pulse
    begin = max(0, signals.shape[0] - N_seg)
    start, stop = ChannelMath.find_interval(signals[begin:, m], N_seg)
    start = start + begin
    stop = int(min(stop + begin, signals.shape[0]))
    return signals[start:stop, :], start, stop

  def peak_parabolic(h, p):
    # h: the impulse response, p: the sample of the peak
    # Fit a parabola through the three samples around the peak
    # The top of the parabola is between two samples
    if p <= 0 or p >= len(h) - 1:
        return p
    y0 = np.abs(h[p - 1])
    y1 = np.abs(h[p])
    y2 = np.abs(h[p + 1])
    d = y0 - 2 * y1 + y2
    # print(p, y0, y1, y2)
    if d == 0:
        return p
    return p + 0.5 * (y0 - y2) / d