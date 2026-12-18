import base64
from io import BytesIO
import unittest
from unittest.mock import Mock, patch

import numpy as np
from scipy.io import wavfile

from modules.control_center.controls import Controls, signal_settings
from modules.control_center.motion import initial_state


class BeaconTests(unittest.TestCase):
    def setUp(self):
        self.controls = Controls(None)

    def test_carrier_and_level_in_recording(self):
        for carrier in (10000, 12000, 15000, 17300):
            data = dict(action="record", mode="sim", xy=[160, 220], count=2,
                        hz=5, carrier_hz=carrier, volume=25)
            result = self.controls.command(data)
            rate, audio = wavfile.read(BytesIO(base64.b64decode(result["wav"])))
            self.assertEqual(audio.shape, (19200, 5))
            self.assertAlmostEqual(float(np.abs(audio).max()), .25, delta=.01)
            peak = np.argmax(abs(np.fft.rfft(audio[:, 0]))) * rate / len(audio)
            self.assertAlmostEqual(peak, carrier, delta=15)
            self.assertTrue(result["preview"])

    def test_custom_layout_and_muting(self):
        data = dict(action="motion", dt=.1, horizon=.5, state=initial_state([160, 220]),
                    throttle=0, steer=0, sample=True, carrier_hz=12000,
                    geometry=[[25,20,45],[460,0,50],[460,460,50],[0,460,50],[0,230,80]])
        np.testing.assert_allclose(self.controls.command(data)["measurement"], [160,220], atol=2)
        self.assertIsNone(self.controls.command(dict(data, volume=0))["measurement"])

    def test_invalid_signal(self):
        for data in (dict(volume=-1), dict(volume=101), dict(carrier_hz=3000),
                     dict(carrier_hz=20001), dict(carrier_hz=3.5)):
            with self.assertRaises(ValueError):
                signal_settings(data)

    @patch("modules.control_center.controls.Timer")
    def test_real_burst_and_stop(self, timer):
        car = self.controls.car = Mock()
        self.controls.owner = "test"
        request = dict(mode="real", token="test")
        self.controls.command(dict(request, action="beacon-burst", hz=4, count=3, carrier_hz=10000))
        self.assertEqual(car.BEACON_CARRIER_FREQUENCY, 10000)
        self.assertEqual(car.BEACON_REPETITION_COUNT, 750)
        car.start_beacon.assert_called_once()
        timer.return_value.start.assert_called_once()
        self.controls.command(dict(request, action="beacon-off"))
        timer.return_value.cancel.assert_called_once()
        self.assertEqual(car.BEACON_CARRIER_FREQUENCY, 15000)
        self.assertIsNone(self.controls.beacon_hz)
