"""Advance and forecast a field pose using the measured Module 4 dynamics."""
from copy import deepcopy
from math import ceil, pi

import numpy as np

from ..module4.dynamics import KittDynamics


def initial_state(xy):
    return dict(xy=xy, heading=pi/2, speed=0., direction=1, active=False,
                target=False, delay=0.)


def model_from(state):
    model = KittDynamics(5.6, .335, 5.9, 8.3, rolling_friction=1.2)

    # Field coordinates come in as cm. Module 4 does the driving maths in metres.
    model.position = np.asarray(state["xy"], dtype=float) / 100
    # print(state['xy'], model.position)
    model.orientation = float(state["heading"])
    model.velocity = float(state["speed"])
    model.active_motor = state["active"]
    model.target_motor = state["target"]
    model.switch_time = float(state["delay"])
    # print(model.velocity, model.orientation, model.switch_time)
    return model


def advance(model, direction, throttle, steer, seconds):
    # Module 4 uses a positive speed. Reverse changes the travel heading.
    # Split a long update into short steps so a turn is drawn as a curve even when the
    # browser updates slowly.
    count = max(1, ceil(seconds / .025))
    # print(seconds, count, seconds/count)
    for _ in range(count):
        if throttle and throttle != direction and model.velocity < .01:
            model.orientation += pi
            direction = throttle
            # print(throttle, direction, model.orientation)
        radius = direction * steer * .85 if steer else float("inf")
        # print(direction, radius, throttle)
        model.update(throttle == direction, radius, seconds/count)
        bounded = np.clip(model.position, 0, 4.60)
        # print(model.position, bounded)
        if not np.array_equal(bounded, model.position):
            model.velocity = 0.
            model.position = bounded
            # print(model.position, model.velocity)
    return direction


def integrate(state, throttle, steer, dt, horizon):
    model = model_from(state)
    old_speed = model.velocity
    direction = advance(model, state["direction"], throttle, steer, dt)
    xy = (model.position * 100).tolist()
    # print(xy, direction, dt)
    state = dict(xy=xy, speed=model.velocity, heading=model.orientation, direction=direction,
                 active=model.active_motor, target=model.target_motor,
                 delay=max(0., model.switch_time-model.time))
    acceleration = (model.velocity-old_speed)/dt if dt else 0.
    # print(old_speed, model.velocity, dt)
    path = [xy]
    # Run the prediction on a copy so looking ahead doesn't move the actual car.
    # Straight-line estimate for comparison with the model.
    # heading = np.array([np.cos(model.orientation), np.sin(model.orientation)])
    # endpoint = model.position + heading * model.velocity * horizon
    forecast = deepcopy(model)
    for _ in range(8):
        direction = advance(forecast, direction, throttle, steer, horizon/8)
        # print(forecast.position, forecast.velocity)
        # The model uses a NumPy array in metres. The browser expects a plain [x, y]
        # list in centimetres.
        path.append((forecast.position*100).tolist())
        # print(horizon, path[-1])
    # print(xy, model.velocity, acceleration)
    return dict(state=state, path=path, acceleration=acceleration)


def pulse_settings(data):
    count = data.get("count", 10)
    hz = data.get("hz", 5)
    # print(count, hz)
    if type(count) is not int or not 1 <= count <= 100 or not 1 <= hz <= 10:
        raise ValueError("Choose 1–100 pulses at 1–10 Hz.")
    return count, hz
