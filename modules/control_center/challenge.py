from copy import deepcopy
from math import atan2, cos, hypot, isfinite, pi, sin

from .motion import advance, model_from


FIELD_SIZE_CM = 460
START_EDGE_TOLERANCE_CM = 50
ARRIVAL_TOLERANCE_CM = 30
ALIGNMENT_TOLERANCE_RAD = pi / 30
CORRECTION_TOLERANCE_RAD = pi / 18
MODEL_STEP_S = .025


def heading_from_field_edge(position):
    x, y = map(float, position)
    if not (isfinite(x) and isfinite(y) and 0 <= x <= FIELD_SIZE_CM and 0 <= y <= FIELD_SIZE_CM):
        raise ValueError("The starting position must be within the 460 cm field.")

    edges = [
        (x, 0.0),
        (FIELD_SIZE_CM - x, pi),
        (y, pi / 2),
        (FIELD_SIZE_CM - y, -pi / 2),
    ]
    distance, heading = min(edges, key=lambda edge: edge[0])
    if distance > START_EDGE_TOLERANCE_CM:
        raise ValueError("Challenge A must start within 50 cm of a field edge.")
    return heading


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


def predict_stopping_displacement(model, throttle, steer, latency):
    if throttle not in (0, 1) or steer not in (-1, 0, 1):
        raise ValueError("Invalid driving command for stopping prediction.")
    if not isfinite(latency) or latency < 0:
        raise ValueError("Stopping prediction latency must be non-negative.")

    forecast = deepcopy(model)
    start = forecast.position.copy()
    elapsed = 0.0
    while elapsed < latency:
        step = min(MODEL_STEP_S, latency - elapsed)
        advance(forecast, 1, throttle, steer, step)
        elapsed += step

    for _ in range(round(30 / MODEL_STEP_S)):
        advance(forecast, 1, 0, 0, MODEL_STEP_S)
        if not forecast.active_motor and forecast.velocity <= .02:
            displacement = (forecast.position - start) * 100
            return float(displacement[0]), float(displacement[1])
    raise RuntimeError("The car model could not predict the stopping distance.")
