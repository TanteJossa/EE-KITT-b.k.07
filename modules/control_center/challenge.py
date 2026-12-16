from copy import deepcopy
from math import atan2, cos, hypot, isfinite, pi, sin

from .motion import TURN_RADIUS_M, advance, model_from


FIELD_SIZE_CM = 460
HEADING_PROBE_DISTANCE_CM = 20
BRAKE_TRIGGER_TOLERANCE_CM = 10
ARRIVAL_TOLERANCE_CM = 10
ALIGNMENT_TOLERANCE_RAD = pi / 30
CORRECTION_TOLERANCE_RAD = pi / 18
MODEL_STEP_S = .025
WAYPOINT_APPROACH_DISTANCE_RADII = 2.25


def heading_from_displacement(start, end):
    start_x, start_y = map(float, start)
    end_x, end_y = map(float, end)
    if not all(map(isfinite, (start_x, start_y, end_x, end_y))):
        raise ValueError("Probe positions must be finite.")
    dx, dy = end_x - start_x, end_y - start_y
    if hypot(dx, dy) < HEADING_PROBE_DISTANCE_CM:
        return None
    return atan2(dy, dx)


def distance_to_segment(start, end, point):
    start_x, start_y = map(float, start)
    end_x, end_y = map(float, end)
    point_x, point_y = map(float, point)
    dx, dy = end_x - start_x, end_y - start_y
    length_squared = dx * dx + dy * dy
    if length_squared == 0:
        return hypot(point_x - start_x, point_y - start_y)
    fraction = max(
        0.0,
        min(1.0, ((point_x - start_x) * dx + (point_y - start_y) * dy) / length_squared),
    )
    closest_x = start_x + fraction * dx
    closest_y = start_y + fraction * dy
    return hypot(point_x - closest_x, point_y - closest_y)


def plan_waypoint_approach(waypoint, destination):
    target_geometry(waypoint, destination, 0.0)
    waypoint_x, waypoint_y = map(float, waypoint)
    destination_x, destination_y = map(float, destination)
    dx, dy = destination_x - waypoint_x, destination_y - waypoint_y
    if hypot(dx, dy) <= BRAKE_TRIGGER_TOLERANCE_CM:
        raise ValueError("Destinations 2 and 3 must be separated by more than 10 cm.")

    heading = atan2(dy, dx)
    unit_x, unit_y = cos(heading), sin(heading)
    radius_cm = TURN_RADIUS_M * 100
    clearance_x = (
        waypoint_x / unit_x if unit_x > 1e-9
        else (FIELD_SIZE_CM - waypoint_x) / -unit_x if unit_x < -1e-9
        else float("inf")
    )
    clearance_y = (
        waypoint_y / unit_y if unit_y > 1e-9
        else (FIELD_SIZE_CM - waypoint_y) / -unit_y if unit_y < -1e-9
        else float("inf")
    )
    available = min(clearance_x, clearance_y) - 5
    if available < radius_cm:
        raise ValueError(
            "Destination 2 is too close to the field edge for a safe "
            "110 cm-radius approach toward destination 3."
        )

    approach_distance = min(
        WAYPOINT_APPROACH_DISTANCE_RADII * radius_cm, available
    )
    staging_point = [
        waypoint_x - approach_distance * unit_x,
        waypoint_y - approach_distance * unit_y,
    ]
    return {
        "heading": heading,
        "staging_point": staging_point,
        "staging_distance_cm": approach_distance,
    }


def wrap_angle(angle):
    return (angle + pi) % (2 * pi) - pi


def target_geometry(position, target, heading):
    x, y = map(float, position)
    target_x, target_y = map(float, target)
    if (not all(map(isfinite, (x, y, target_x, target_y, heading)))
            or not all(0 <= coordinate <= FIELD_SIZE_CM
                       for coordinate in (x, y, target_x, target_y))):
        raise ValueError("Live position and destination must be within the 460 cm field.")
    dx, dy = target_x - x, target_y - y
    distance = hypot(dx, dy)
    error = wrap_angle(atan2(dy, dx) - heading)
    along = dx * cos(heading) + dy * sin(heading)
    cross = -dx * sin(heading) + dy * cos(heading)
    return distance, error, along, cross


def predict_steering_duration(model, angle_error, steer):
    if steer not in (-1, 1):
        raise ValueError("Steering direction must be -1 or 1.")
    target_rotation = abs(wrap_angle(angle_error))
    if target_rotation <= ALIGNMENT_TOLERANCE_RAD:
        return 0.0

    forecast = deepcopy(model)
    starting_heading = forecast.orientation
    elapsed = 0.0
    while elapsed < 30:
        advance(forecast, 1, 1, steer, MODEL_STEP_S)
        elapsed += MODEL_STEP_S
        turned = steer * (forecast.orientation - starting_heading)
        if turned >= target_rotation:
            return elapsed
    raise RuntimeError("The car model could not predict the steering time.")


def new_challenge_model(position, heading):
    return model_from({
        "xy": position,
        "heading": heading,
        "speed": 0.0,
        "direction": 1,
        "active": False,
        "target": False,
        "delay": 0.0,
    })
