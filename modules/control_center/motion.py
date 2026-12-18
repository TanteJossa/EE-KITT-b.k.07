"""Advance and forecast a field pose using the measured Module 4 dynamics."""
from copy import deepcopy
from math import ceil, pi

import numpy as np

from ..module4.dynamics import KITT_Dynamics


TURN_RADIUS_M = 1.10


def initial_state(xy):
    return dict(xy=xy, heading=pi/2, speed=0., direction=1, active=0,
                target=0, delay=0.)


def model_from(state):
    model = KITT_Dynamics(
        mass=5.6,
        wheelbase=.335,
        friction_coefficient=4.7,
        motor_force=9.0,
        rolling_friction=1.7,
        t_delay_start=.50,
        t_delay_stop=.40,
    )

    # Board cm -> model metres
    model.position = np.asarray(state["xy"], dtype=float) / 100
    # print(state['xy'], model.position)
    model.orientation = float(state["heading"])
    model.velocity = float(state["speed"])
    model.active_motor = state["active"]
    model.target_motor = state["target"]
    model.switch_time = float(state["delay"])
    # print(model.velocity, model.orientation, model.switch_time)
    return model


def advance(model, throttle, steer, seconds):
    # Short steps keep the turn curved at forward and reverse speeds.
    count = max(1, ceil(seconds / .025))
    # print(seconds, count, seconds/count)
    for _ in range(count):
        direction = 1 if model.velocity >= 0 else -1
        if throttle and throttle != direction and model.velocity < .01:
            model.orientation += pi
            direction = throttle
            # print(throttle, direction, model.orientation)
        radius = direction * steer * TURN_RADIUS_M if steer else float("inf")
        # print(direction, radius, throttle)
        model.update(throttle == direction, radius, seconds/count)
        bounded = np.clip(model.position, 0, 4.60)
        # print(model.position, bounded)
        if not np.array_equal(bounded, model.position):
            model.velocity = 0.
            model.position = bounded
            # print(model.position, model.velocity)
    return model.velocity


def integrate(state, throttle, steer, dt, horizon):
    model = model_from(state)
    old_speed = model.velocity
    advance(model, throttle, steer, dt)
    xy = (model.position * 100).tolist()
    # print(xy, model.velocity, dt)
    state = dict(xy=xy, speed=float(model.velocity), heading=float(model.orientation),
                 direction=1 if model.velocity >= 0 else -1,
                 active=int(model.active_motor), target=int(model.target_motor),
                 delay=float(max(0., model.switch_time-model.time)))
    acceleration = float((model.velocity-old_speed)/dt) if dt else 0.
    # print(old_speed, model.velocity, dt)
    path = [xy]
    # Forecast on a copy. Keep current pose.
    # Straight-line comparison
    # heading = np.array([np.cos(model.orientation), np.sin(model.orientation)])
    # endpoint = model.position + heading * model.velocity * horizon
    forecast = deepcopy(model)
    for _ in range(8):
        advance(forecast, throttle, steer, horizon/8)
        # print(forecast.position, forecast.velocity)
        # NumPy metres -> [x, y] in cm
        path.append((forecast.position*100).tolist())
        # print(horizon, path[-1])
    # print(xy, model.velocity, acceleration)
    return dict(state=state, path=path, acceleration=acceleration)


def pulse_settings(data):
    count = data.get("count", 10)
    hz = data.get("hz", 5)
    # print(count, hz)
    if type(count) is not int or not 1 <= count <= 100 or type(hz) not in (int, float) or not 1 <= hz <= 10:
        raise ValueError("Choose 1–100 pulses at 1–10 Hz.")
    return count, hz
