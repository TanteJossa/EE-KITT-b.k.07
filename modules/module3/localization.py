import numpy as np
from scipy.fft import next_fast_len, rfft, irfft
from .channel_math import ChannelMath
from .grid import best_point, grid_points, refine_points, relative_delays, travel_samples

from KITT_Simulator.array_geometry import MIC_POSITIONS as M_loc


class Localization:
    """Locate a beacon from arrival-time differences, in centimeters."""

    use_last_period = False
    channel_estimate = staticmethod(ChannelMath.ch3)
    interpolate_peak = False

    def __init__(
        self, refSignal, Fs, bitfreq, repcount, reprate, *,
        mic_positions=None, source_height=35,
    ):
        self.refSignal = refSignal
        self.Fs = Fs
        self.bitfreq = bitfreq
        self.repcount = repcount
        self.reprate = reprate
        self.N_seg = int(round(self.Fs / self.reprate))
        self.step = 5
        self.bounds = ((0, 460), (0, 460))
        self.source_height = float(source_height)
        self.mic_positions = np.array(M_loc if mic_positions is None else mic_positions, dtype=float)
        if (
            self.mic_positions.ndim != 2 or self.mic_positions.shape[1] != 3
            or len(self.mic_positions) < 3 or not np.isfinite(self.mic_positions).all()
        ):
            raise ValueError("Supply at least three finite microphone positions as (x, y, z) in cm.")
        if not np.isfinite(self.source_height):
            raise ValueError("Speaker height must be finite.")

        self.ref_start, self.ref_stop = ChannelMath.find_interval(self.refSignal, self.N_seg)
        self.ref_pulse = self.refSignal[self.ref_start:self.ref_stop]

    def locate(self, recording):
        if self.use_last_period:
            window = recording[-self.N_seg:, :]
        else:
            window, _, _ = ChannelMath.cut_signals(recording, self.N_seg)
        return self.compare_tdoas(self.calculate_tdoas(window, self.ref_pulse))

    def compare_tdoas(self, tdoas):
        points = grid_points(self.bounds, self.step)
        return best_point(points, self.point_delays(points), tdoas)

    def point_delays(self, points):
        # The search grid only stores x and y. Add the speaker height to each row
        # before measuring the 3D paths to the mics.
        positions = np.column_stack((points, np.full(len(points), self.source_height)))
        return self.make_true_tdoas_grid(positions, self.mic_positions)

    def make_true_tdoas(self, x_pos, M_loc):
        return relative_delays(travel_samples(x_pos, M_loc, self.Fs))

    def make_true_tdoas_grid(self, points, M_loc):
        return self.make_true_tdoas(points, M_loc)

    def find_tdoa(self, toa):
        toa = np.asarray(toa)
        return toa[None, :] - toa[:, None]

    def find_toa(self, Y, x):
        delays = np.zeros(Y.shape[1])
        for i in range(Y.shape[1]):
            h = self.channel_estimate(x, Y[:, i])
            peak = np.argmax(np.abs(h))
            # print(i, peak)
            if self.interpolate_peak:
                peak = ChannelMath.peak_parabolic(h, peak)
            delays[i] = peak / self.Fs
        return delays

    def calculate_tdoas(self, recording, x, *, negative=False):
        toa = self.find_toa(recording, x)
        tdoa = relative_delays(toa) * self.Fs
        # print(toa, tdoa)
        tdoa = (tdoa + self.N_seg / 2) % self.N_seg - self.N_seg / 2
        # print(tdoa, negative)
        return -tdoa if negative else tdoa


class LocalizationCoarse(Localization):
    def __init__(self, *args, **geometry):
        super().__init__(*args, **geometry)
        self.step = 10


class LocalizationCh2(Localization):
    channel_estimate = staticmethod(ChannelMath.ch2)


class LocalizationParabolic(Localization):
    interpolate_peak = True


class LocalizationCh2Parabolic(LocalizationCh2):
    interpolate_peak = True


# Correlate all microphones at once using the same reference spectrum.
class LocalizationCh2ParabolicFast(LocalizationCh2Parabolic):

    def __init__(self, *args, **geometry):
        super().__init__(*args, **geometry)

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
        # Each column is one mic. Transform along the sample axis, then broadcast the
        # same reference spectrum across all the columns.
        Yf = rfft(Y, self.N_fft, axis=0)
        h = irfft(Yf * self.X_rev[:, np.newaxis], self.N_fft, axis=0)
        h = h / self.alpha
        # print(Yf.shape, h.shape)

        delays = np.zeros(Y.shape[1])
        for i in range(Y.shape[1]):
            peak_index = np.argmax(np.abs(h[:, i]))
            delays[i] = ChannelMath.peak_parabolic(h[:, i], peak_index) / self.Fs
            # print(i, peak_index, delays[i])

        return delays


class LocalizationCh2ParabolicFastGrid(LocalizationCh2ParabolicFast):
    def __init__(self, *args, **geometry):
        super().__init__(*args, **geometry)
        self.grid_points = grid_points(self.bounds, self.step)
        # The mics stay put between pulses, so we can reuse the expected delays for every grid point.
        self.grid_tdoas = self.point_delays(self.grid_points)

    def compare_tdoas(self, tdoas):
        # Keep the loop version for the benchmark against the vectorized search.
        errors = [np.linalg.norm(tdoas - expected) for expected in self.grid_tdoas]
        return tuple(map(float, self.grid_points[np.argmin(errors)]))


class LocalizationCh2ParabolicNoCut(LocalizationCh2Parabolic):
    use_last_period = True


class LocalizationCh2ParabolicFastGridNoCut(LocalizationCh2ParabolicFastGrid):
    use_last_period = True


class LocalizationCh2ParabolicFastGridNoCutVector(LocalizationCh2ParabolicFastGridNoCut):
    def compare_tdoas(self, tdoas):
        return best_point(self.grid_points, self.grid_tdoas, tdoas)


class LocalizationCh2ParabolicFastGridNoCutVectorRefine(LocalizationCh2ParabolicFastGridNoCutVector):
    def compare_tdoas(self, tdoas):
        x, y = super().compare_tdoas(tdoas)
        # print(x, y, tdoas)
        return self.refine_tdoas(tdoas, x, y)

    def refine_tdoas(self, tdoas, x_center, y_center):
        points = refine_points((x_center, y_center), self.bounds, self.step)
        return best_point(points, self.point_delays(points), tdoas)
