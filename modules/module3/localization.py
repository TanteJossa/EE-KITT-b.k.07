import numpy as np
from scipy.fft import next_fast_len, rfft, irfft
from .channel_math import ChannelMath

# Microphone positions (x, y, z) in cm, from Recordings/set_up.txt
M_loc = np.array([[0, 0, 50], [460, 0, 50], [460, 460, 50],
                  [0, 460, 50], [0, 230, 80]])


class Localization:
  """
  The Localization class processes multi-microphone audio recordings
  to estimate the position of a sound source (e.g., KITT) using Time
  Difference of Arrival (TDOA) measurements.

  Attributes:
  - recording (numpy.ndarray): A 2D array containing the recordings
    from multiple microphones.  Shape is (num_samples, num_mics).
  - refSignal (numpy.ndarray): The reference signal used for channel
    estimation.
  - Fs (int): The sampling frequency of the recordings.
  - mic_positions (numpy.ndarray): Array containing the positions of
    the microphones in centimeters.
  - locate (tuple): Estimated (x, y) position of the sound source.
  """

  def __init__(self, refSignal, Fs, bitfreq, repcount, reprate):
    """
    Initialize the Localization object with the given recordings and
    parameters. The refsignal gets segmented and the result is stored

    Parameters:
    - refSignal (numpy.ndarray): A 1D numpy array containing the
      reference signal used for channel estimation.
    - Fs (int): The sampling frequency of the recordings in Hz.
    """
    self.refSignal = refSignal
    self.Fs = Fs
    self.bitfreq = bitfreq
    self.repcount = repcount
    self.reprate = reprate
    # One pulse repetition period in samples. Module 1 defines
    # reprate = bitfreq / repcount, so the period follows from the inputs.
    self.N_seg = int(round(self.Fs / self.reprate))
    self.step = 5  # grid step in cm, change it in a subclass

    # Take one pulse from the reference signal, one time.
    # A recording of a driving car is long, so the pulse of the recording
    # and the reference pulse do not have the same sample numbers.
    self.ref_start, self.ref_stop = ChannelMath.find_interval(
        self.refSignal, self.N_seg)
    self.ref_pulse = self.refSignal[self.ref_start:self.ref_stop]

  def locate(self, recording):
    """
    Process a recording to estimate the 2D position of the sound source.
    - recording (numpy.ndarray): A 2D numpy array of shape
      (num_samples, num_mics) containing the recordings from multiple
      microphones.  Each column corresponds to a microphone.
    - A global variable M_pos storing the microphone locations is also used

    This method performs the following steps:
    - Segments the recording to find the segment containing the last complete pulse
    - Calculates the Time Difference of Arrival (TDOA) between microphone pairs using the extracted pulse.
    - Estimates the 2D coordinates of the sound source using the TDOA measurements and a grid search

    Returns:
    - x_car (float): Estimated x-coordinate of the sound source in centimeters.
    - y_car (float): Estimated y-coordinate of the sound source in centimeters.
    """
    
    # Cut the recording to the latest complete pulse
    cut_recording, start, stop = ChannelMath.cut_signals(recording, self.N_seg)

    tdoas = self.calculate_tdoas(cut_recording, self.ref_pulse)

    # compare the measured tdoas with the grid and return the best point
    return self.compare_tdoas(tdoas)

  def compare_tdoas(self, tdoas):
    # compare the measured tdoas with every point in the grid
    x_coarse = np.arange(0, 461, self.step)
    y_coarse = np.arange(0, 461, self.step)

    smallest_error = np.inf
    best_position = (0, 0)
    # scan over coarse grid
    for x in x_coarse:
        for y in y_coarse:

            true_tdoas = self.make_true_tdoas(np.array([x, y, 35]), M_loc)
            error = np.linalg.norm(tdoas - true_tdoas)
            if error < smallest_error:
                smallest_error = error
                best_position = (x, y)

    return (float(best_position[0]), float(best_position[1]))

  def make_true_tdoas(self, x_pos, M_loc):
      # x_pos: 3D position of the beacon in cm, for example [230, 230, 25]
      # M_loc: microphone positions in cm
      # return: TDOA of each microphone relative to microphone 1, in samples

      d = np.linalg.norm(M_loc - x_pos, axis=1)   # distance in cm
      toa = d / (343 * 100) * self.Fs                  # travel time in samples
      return toa - toa[0]                         # TDOA in samples

  def find_tdoa(self, toa):
    tdoa = np.full((len(toa), len(toa)), -1.0)  # Initialize TDOA matrix with -1
    for (index, microphone) in enumerate(toa):
      for (index2, microphone2) in enumerate(toa):

        # Calculate the TDOA (in seconds) and keep the sign
        tdoa_value = microphone2 - microphone

        # Store the TDOA for the microphone pair in a matrix 'tdoa'
        tdoa[index][index2] = tdoa_value

    return tdoa
  

  def find_toa(self, Y, x):
    # Y has one column for each microphone
    delays = np.zeros(Y.shape[1])

    for i in range(Y.shape[1]):
        microphone = Y[:, i]

        # Estimate the channel: x is the reference, microphone is the received signal
        h = ChannelMath.ch3(x, microphone)
        # Identify the peak in the channel impulse response
        peak_index = np.argmax(np.abs(h))
        # Calculate the TOA (in seconds)
        delays[i] = peak_index / self.Fs

    return delays

  # Put your ch3 function here

  def calculate_tdoas(self, recording, x):
    toa = self.find_toa(recording, x)     # a vector with Mc time-of-arrivals, in seconds
    tdoa = (toa - toa[0]) * self.Fs       # TDOA in samples, relative to microphone 1
    # the beacon repeats every N_seg samples, so wrap the TDOA into one period
    N_seg = self.N_seg
    tdoa = (tdoa + N_seg / 2) % N_seg - N_seg / 2
    return tdoa

# a second version of the class, with a coarser grid of 10 cm
class LocalizationCoarse(Localization):
    def __init__(self, refSignal, Fs, bitfreq, repcount, reprate):
        super().__init__(refSignal, Fs, bitfreq, repcount, reprate)
        self.step = 10
        
        
# a second version of the class, with a coarser grid of 10 cm
class LocalizationCh2(Localization):
    
  def find_toa(self, Y, x):
    # Y has one column for each microphone
    delays = np.zeros(Y.shape[1])

    for i in range(Y.shape[1]):
        microphone = Y[:, i]

        # Estimate the channel: x is the reference, microphone is the received signal
        h = ChannelMath.ch2(x, microphone)
        # Identify the peak in the channel impulse response
        peak_index = np.argmax(np.abs(h))
        # Calculate the TOA (in seconds)
        delays[i] = peak_index / self.Fs

    return delays


# a version of the class that puts the peak between two samples
# it fits a parabola through the three samples around the peak
class LocalizationParabolic(Localization):

    def find_toa(self, Y, x):
        # Y has one column for each microphone
        delays = np.zeros(Y.shape[1])

        for i in range(Y.shape[1]):
            microphone = Y[:, i]

            # Estimate the channel with the inverse filter
            h = ChannelMath.ch3(x, microphone)
            # Find the peak, and the top of the parabola around the peak
            peak_index = np.argmax(np.abs(h))
            delays[i] = ChannelMath.peak_parabolic(h, peak_index) / self.Fs

        return delays


# the same, but with the correlation of ch2
class LocalizationCh2Parabolic(Localization):

    def find_toa(self, Y, x):
        delays = np.zeros(Y.shape[1])

        for i in range(Y.shape[1]):
            microphone = Y[:, i]

            h = ChannelMath.ch2(x, microphone)
            peak_index = np.argmax(np.abs(h))
            delays[i] = ChannelMath.peak_parabolic(h, peak_index) / self.Fs

        return delays


# speed option 1: do the ch2 correlation in the frequency domain for all
# microphones at once, and precompute the reference spectrum
class LocalizationCh2ParabolicFast(LocalizationCh2Parabolic):

    def __init__(self, refSignal, Fs, bitfreq, repcount, reprate):
        super().__init__(refSignal, Fs, bitfreq, repcount, reprate)

        # the reference never changes, so we only do this fft once
        self.N_fft = next_fast_len(2 * len(self.ref_pulse))
        self.X_rev = rfft(self.ref_pulse[::-1], self.N_fft)
        self.alpha = np.sum(self.ref_pulse ** 2)

    def find_toa(self, Y, x):
        # x is not used here, we already have the reference spectrum
        Y = np.asarray(Y)
        if Y.ndim == 1:
            Y = Y[:, np.newaxis]

        # Online sources say that the irfft of the product of the fft's is faster than the correlate function, so we do that here
        # we only need the right part
        Yf = rfft(Y, self.N_fft, axis=0)
        h = irfft(Yf * self.X_rev[:, np.newaxis], self.N_fft, axis=0)
        h = h / self.alpha

        delays = np.zeros(Y.shape[1])
        for i in range(Y.shape[1]):
            peak_index = np.argmax(np.abs(h[:, i]))
            delays[i] = ChannelMath.peak_parabolic(h[:, i], peak_index) / self.Fs

        return delays


# speed option 2: precalculate the true tdoa of every grid point
#
# the grid and the mic positions never change, so every point always has
# the same true tdoa. in __init__ we store all points and their true tdoas.
# locate() then only compares the measured tdoa with the stored ones and
# returns the point with the smallest error.
#
# the old code did the true_tdoas calculation inside the locate() loops,
# so it did the same work again every time.
class LocalizationCh2ParabolicFastGrid(LocalizationCh2ParabolicFast):

    def __init__(self, refSignal, Fs, bitfreq, repcount, reprate):
        super().__init__(refSignal, Fs, bitfreq, repcount, reprate)

        # the grid points and their true tdoas never change, so make them once
        self.grid_points = []
        self.grid_tdoas = []

        x_coarse = np.arange(0, 461, self.step)
        y_coarse = np.arange(0, 461, self.step)

        for x in x_coarse:
            for y in y_coarse:
                self.grid_points.append((x, y))
                self.grid_tdoas.append(self.make_true_tdoas(np.array([x, y, 35]), M_loc))

    def locate(self, recording):
        cut_recording, start, stop = ChannelMath.cut_signals(recording, self.N_seg)
        tdoas = self.calculate_tdoas(cut_recording, self.ref_pulse)
        return self.compare_tdoas(tdoas)

    def compare_tdoas(self, tdoas):
        # compare the measured tdoas with every stored true tdoa
        smallest_error = np.inf
        best_index = 0

        for i in range(len(self.grid_points)):
            error = np.linalg.norm(tdoas - self.grid_tdoas[i])

            if error < smallest_error:
                smallest_error = error
                best_index = i

        x, y = self.grid_points[best_index]
        return (float(x), float(y))


# speed option 3: skip cut_signals. the beacon repeats every N_seg samples,
# so the last N_seg samples are always one complete pulse.
# this one is on top of the normal ch2 + parabolic class
class LocalizationCh2ParabolicNoCut(LocalizationCh2Parabolic):

    def locate(self, recording):
        # no need to search for the pulse, just take the last period
        cut_recording = recording[-self.N_seg:, :]
        tdoas = self.calculate_tdoas(cut_recording, self.ref_pulse)
        return self.compare_tdoas(tdoas)


# the same last-pulse trick, but on top of the fast grid class
class LocalizationCh2ParabolicFastGridNoCut(LocalizationCh2ParabolicFastGrid):

    def locate(self, recording):
        # no need to search for the pulse, just take the last period
        cut_recording = recording[-self.N_seg:, :]
        tdoas = self.calculate_tdoas(cut_recording, self.ref_pulse)
        return self.compare_tdoas(tdoas)


# speed option 4: compare all the stored tdoas at once with numpy
#
# before (the loop):
#   smallest_error = inf
#   for i in range(len(self.grid_points)):
#       error = norm(tdoas - self.grid_tdoas[i])
#       if error < smallest_error:
#           smallest_error = error
#           best_index = i
#   that is 8649 python loops and takes about 38 ms.
#
# now:
#   errors = norm(self.grid_tdoas - tdoas, axis=1)
#   best_index = argmin(errors)
#   this does the same thing in one numpy call and takes about 0.4 ms.
class LocalizationCh2ParabolicFastGridNoCutVector(LocalizationCh2ParabolicFastGridNoCut):

    def __init__(self, refSignal, Fs, bitfreq, repcount, reprate):
        super().__init__(refSignal, Fs, bitfreq, repcount, reprate)

        # make one big array so we can compare all points at once
        self.grid_tdoas = np.array(self.grid_tdoas)

    def compare_tdoas(self, tdoas):
        # grid_tdoas is (n_points, 5) and tdoas is (5,).
        # numpy broadcasts tdoas to every row, so we subtract the same
        # measured tdoa from all points at once.
        # norm over axis=1 gives one error per point.
        errors = np.linalg.norm(self.grid_tdoas - tdoas, axis=1)
        best_index = int(np.argmin(errors))

        x, y = self.grid_points[best_index]
        return (float(x), float(y))


# accuracy option 1: coarse grid + local fine grid
#
# the coarse class returns the best point on a 5 cm grid, so the answer is
# always on a 5 cm step. here we take that point and search again on a
# smaller 0.5 cm grid around it.
#
# before:
#   best = compare_tdoas(tdoas)          # best 5 cm point
#
# now:
#   coarse = compare_tdoas(tdoas)        # same best 5 cm point
#   best = refine_tdoas(tdoas, coarse)   # 0.5 cm points around it
class LocalizationCh2ParabolicFastGridNoCutVectorRefine(LocalizationCh2ParabolicFastGridNoCutVector):

    def compare_tdoas(self, tdoas):
        # first the normal coarse search
        x_coarse, y_coarse = super().compare_tdoas(tdoas)

        # then look closer around the coarse point
        return self.refine_tdoas(tdoas, x_coarse, y_coarse)

    def refine_tdoas(self, tdoas, x_center, y_center):
        # small 0.5 cm grid around the coarse point
        x_fine = np.arange(x_center - self.step, x_center + self.step + 0.01, 0.5)
        y_fine = np.arange(y_center - self.step, y_center + self.step + 0.01, 0.5)
        x_fine = x_fine[(x_fine >= 0) & (x_fine <= 460)]
        y_fine = y_fine[(y_fine >= 0) & (y_fine <= 460)]

        # meshgrid makes every (x, y) combination.
        # simple example with x = [1, 2] and y = [10, 20]:
        #   X = [[1, 1],
        #        [2, 2]]       # x repeated over the columns
        #   Y = [[10, 20],
        #        [10, 20]]     # y repeated over the rows
        X, Y = np.meshgrid(x_fine, y_fine, indexing="ij")

        # ravel turns a 2D array into one long list, row by row:
        #   X.ravel() = [1, 1, 2, 2]
        #   Y.ravel() = [10, 20, 10, 20]
        #
        # stack puts the columns next to each other, so each row is one point:
        #   points = [[1, 10, 35],
        #             [1, 20, 35],
        #             [2, 10, 35],
        #             [2, 20, 35]]
        points = np.stack([X.ravel(), Y.ravel(), np.full(X.size, 35)], axis=1)
        true_tdoas = self.make_true_tdoas_grid(points, M_loc)

        # one error per point, then argmin gives the index of the best one.
        # X.ravel()[best] and Y.ravel()[best] give its x and y back.
        errors = np.linalg.norm(true_tdoas - tdoas, axis=1)
        best = int(np.argmin(errors))

        return (float(X.ravel()[best]), float(Y.ravel()[best]))

    def make_true_tdoas_grid(self, points, M_loc):
        # points is (n_points, 3) and M_loc is (5, 3).
        # points[:, np.newaxis, :] makes it (n_points, 1, 3)
        # M_loc[np.newaxis, :, :] makes it (1, 5, 3)
        # numpy broadcasts them to (n_points, 5, 3), so for every point it
        # subtracts every microphone position.
        #
        # simple example with 2 points and 2 mics (z = 0 here to keep it easy):
        #   points = [[0, 0, 0],
        #             [1, 1, 0]]
        #   M_loc  = [[0, 0, 0],
        #             [3, 0, 0]]
        #
        #   points[:, None, :] - M_loc[None, :, :]
        #   = [[[ 0, 0, 0], [-3, 0, 0]],
        #      [[ 1, 1, 0], [-2, 1, 0]]]
        #
        # norm(..., axis=2) takes the length of every 3D vector:
        #   d = [[0.00, 3.00],
        #        [1.41, 2.24]]
        # so d[i, j] is the distance from point i to mic j.
        d = np.linalg.norm(points[:, np.newaxis, :] - M_loc[np.newaxis, :, :], axis=2)

        toa = d / (343 * 100) * self.Fs

        # toa[:, :1] is the toa of mic 0, shape (n_points, 1).
        # subtracting it from every column gives the tdoa relative to mic 0.
        return toa - toa[:, :1]

