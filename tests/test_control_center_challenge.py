import math
import unittest

from modules.control_center.challenge import (
    heading_from_field_edge,
    new_challenge_model,
    predict_steering_duration,
    predict_stopping_displacement,
    target_geometry,
)


class ChallengeGeometryTests(unittest.TestCase):
    def test_heading_points_inward_from_each_field_edge(self):
        self.assertEqual(heading_from_field_edge((0, 200)), 0)
        self.assertEqual(heading_from_field_edge((460, 200)), math.pi)
        self.assertEqual(heading_from_field_edge((200, 0)), math.pi / 2)
        self.assertEqual(heading_from_field_edge((200, 460)), -math.pi / 2)

    def test_start_must_be_near_an_edge(self):
        with self.assertRaisesRegex(ValueError, "within 50 cm"):
            heading_from_field_edge((230, 230))

    def test_target_geometry_reports_heading_and_forward_distance(self):
        distance, error, along, cross = target_geometry((100, 100), (100, 300), 0)
        self.assertEqual(distance, 200)
        self.assertAlmostEqual(error, math.pi / 2)
        self.assertAlmostEqual(along, 0)
        self.assertAlmostEqual(cross, 200)

    def test_steering_duration_increases_with_required_turn(self):
        model = new_challenge_model([100, 100], 0)
        quarter_turn = predict_steering_duration(model, math.pi / 2, 1)
        half_turn = predict_steering_duration(model, math.pi, 1)
        self.assertGreater(quarter_turn, 0)
        self.assertGreater(half_turn, quarter_turn)
        self.assertEqual(model.orientation, 0)

    def test_stopping_prediction_accounts_for_latency_and_speed(self):
        model = new_challenge_model([100, 100], 0)
        model.velocity = .7
        model.active_motor = True
        model.target_motor = True
        no_latency = predict_stopping_displacement(model, 1, 0, 0)
        delayed = predict_stopping_displacement(model, 1, 0, .5)
        self.assertGreater(no_latency[0], 0)
        self.assertGreater(delayed[0], no_latency[0])

        slower_model = new_challenge_model([100, 100], 0)
        slower_model.velocity = .3
        slower_model.active_motor = True
        slower_model.target_motor = True
        slower_stop = predict_stopping_displacement(slower_model, 1, 0, 0)
        self.assertGreater(no_latency[0], slower_stop[0])

    def test_rejects_out_of_field_localization(self):
        with self.assertRaisesRegex(ValueError, "within the 460 cm field"):
            target_geometry((461, 100), (300, 100), 0)


if __name__ == "__main__":
    unittest.main()
