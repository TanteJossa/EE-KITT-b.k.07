"""Replay a small synthetic five-mic recording without connecting the car."""
import unittest
from unittest.mock import patch

import numpy as np

from modules.control_center.track import PositionTrack
from modules.module3.grid import travel_samples
from modules.module3.localization import LocalizationCh2ParabolicFastGridNoCutVectorRefine


class LivePulseTests(unittest.TestCase):
    def setUp(self):
        self.rng = np.random.default_rng(7)
        self.pulse = np.zeros(9600)
        self.pulse[:200] = self.rng.normal(0, .1, 200)
        self.finder = LocalizationCh2ParabolicFastGridNoCutVectorRefine(
            self.pulse, 48000, 3000, 600, 5, source_height=27)
        times = travel_samples([120, 230, 27], self.finder.mic_positions, 48000)
        self.audio = np.column_stack([np.roll(self.pulse, round(t)) for t in times])

    def test_valid_pulse(self):
        position, info = self.finder.check_window(self.audio, 15000)
        np.testing.assert_allclose(position, [120, 230], atol=1)
        self.assertLess(info["rms_samples"], 1)
        self.assertEqual(len(info["match"]), 5)

    def test_only_two_mics_connected(self):
        self.audio[:, 2:] = 1/32768
        position, info = self.finder.check_window(self.audio, 15000)
        self.assertIsNone(position)
        self.assertEqual(info["message"], "Too quiet: M3, M4, M5")
        self.assertGreater(info["match"][0], .1)
        self.assertEqual(info["match"][2:], [0, 0, 0])
        self.assertIn("band_percent", info)

    def test_noise_without_pulse(self):
        self.audio[:, 3] = self.rng.normal(0, .1, 9600)
        position, info = self.finder.check_window(self.audio, 15000)
        self.assertIsNone(position)
        self.assertIn("Weak pulse match", info["message"])

    def test_impossible_pair_delay(self):
        self.audio[:, 1] = np.roll(self.audio[:, 1], 1500)
        position, info = self.finder.check_window(self.audio, 15000)
        self.assertIsNone(position)
        self.assertIn("Impossible", info["message"])

    def test_inconsistent_delays(self):
        self.audio[:, 4] = np.roll(self.audio[:, 4], 150)
        position, info = self.finder.check_window(self.audio, 15000)
        self.assertIsNone(position)
        self.assertGreater(info["rms_samples"], 20)

    @patch("modules.control_center.track.monotonic")
    def test_rejection_does_not_refresh_last_position(self, clock):
        track = PositionTrack()
        clock.return_value = 10
        track.append(.2, (120, 230))
        clock.return_value = 12
        track.append(.4, None, {"message": "Too quiet"})
        snapshot = track.snapshot()
        self.assertEqual(snapshot["points"], [[.2, 120, 230]])
        self.assertEqual(snapshot["age_s"], 2)
        self.assertEqual(snapshot["message"], "Too quiet")
