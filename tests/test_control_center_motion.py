import math
import unittest

from modules.control_center.motion import initial_state, integrate


class SimulatorMotionTests(unittest.TestCase):
    def drive(self, throttle, frames, steer=0):
        for _ in range(frames):
            result = integrate(self.state, throttle, steer, .1, .5)
            self.state = result["state"]
        return result["path"]

    def setUp(self):
        self.state = initial_state([230, 230])

    def test_signed_motion_and_forecast_from_rest(self):
        for sign in (1, -1):
            with self.subTest(throttle=sign):
                self.state = initial_state([230, 230])
                self.drive(sign, 4)
                self.assertEqual(self.state["speed"], 0)
                path = self.drive(sign, 6)
                self.assertGreater(sign * self.state["speed"], 0)
                self.assertEqual(self.state["direction"], sign)
                self.assertAlmostEqual(self.state["heading"], math.pi / 2)
                self.assertGreater(sign * (path[0][1] - 230), 0)
                self.assertGreater(sign * (path[-1][1] - path[0][1]), 0)

    def test_switching_motor_direction_preserves_heading_and_inertia(self):
        self.drive(1, 10)
        for sign in (-1, 1):
            self.drive(sign, 1)
            self.assertLess(sign * self.state["speed"], 0)
            self.drive(sign, 13)
            self.assertGreater(sign * self.state["speed"], 0)
            self.assertAlmostEqual(self.state["heading"], math.pi / 2)

    def test_reverse_steering_and_coasting(self):
        self.drive(-1, 10, steer=1)
        self.assertLess(self.state["heading"], math.pi / 2)
        self.drive(0, 30)
        self.assertEqual(self.state["speed"], 0)
        stopped = self.state["xy"]
        self.drive(0, 3)
        self.assertEqual(self.state["xy"], stopped)
