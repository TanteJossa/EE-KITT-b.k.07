import math
import unittest

from modules.control_center.challenge import (
    ARRIVAL_TOLERANCE_CM,
    ARRIVAL_TOLERANCE_CM,
    BRAKE_TRIGGER_TOLERANCE_CM,
    distance_to_segment,
    heading_from_displacement,
    new_challenge_model,
    plan_waypoint_approach,
    predict_steering_duration,
    target_geometry,
)


class ChallengeGeometryTests(unittest.TestCase):
    def test_braking_starts_before_the_tight_arrival_tolerance(self):
        self.assertGreater(BRAKE_TRIGGER_TOLERANCE_CM, ARRIVAL_TOLERANCE_CM)
        self.assertEqual(ARRIVAL_TOLERANCE_CM, 10)

    def test_arrival_tolerance_is_ten_centimeters(self):
        self.assertEqual(ARRIVAL_TOLERANCE_CM, 10)

    def test_heading_probe_has_no_field_edge_restriction(self):
        self.assertIsNone(heading_from_displacement((230, 230), (240, 230)))
        self.assertAlmostEqual(
            heading_from_displacement((230, 230), (230, 260)),
            math.pi / 2,
        )

    def test_distance_to_segment_detects_a_passed_destination(self):
        self.assertAlmostEqual(
            distance_to_segment((0, 0), (100, 0), (50, 20)),
            20,
        )

    def test_waypoint_approach_faces_destination_three_and_stays_in_field(self):
        plan = plan_waypoint_approach((230, 230), (230, 430))
        self.assertAlmostEqual(plan["heading"], math.pi / 2)
        self.assertGreaterEqual(plan["staging_distance_cm"], 110)
        self.assertTrue(all(0 <= coordinate <= 460 for coordinate in plan["staging_point"]))

    def test_waypoint_approach_rejects_insufficient_turning_space(self):
        with self.assertRaisesRegex(ValueError, "too close to the field edge"):
            plan_waypoint_approach((20, 230), (40, 230))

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

    def test_rejects_out_of_field_localization(self):
        with self.assertRaisesRegex(ValueError, "within the 460 cm field"):
            target_geometry((461, 100), (300, 100), 0)


if __name__ == "__main__":
    unittest.main()
