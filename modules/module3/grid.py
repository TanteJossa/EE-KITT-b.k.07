"""Distance and delay calculations shared by car and microphone localization."""

import numpy as np


SOUND_SPEED_CM = 34300


def travel_samples(points, anchors, sample_rate):
    points = np.asarray(points, dtype=float)
    anchors = np.asarray(anchors, dtype=float)
    # print(points.shape, anchors.shape)
    if points.shape[-1] != anchors.shape[-1]:
        raise ValueError("Points and anchors must use the same coordinate dimensions.")
    # The extra axis pairs every candidate with every mic. Summing along the last axis
    # in the norm gives one distance per pair.
    distances = np.linalg.norm(points[..., None, :] - anchors, axis=-1)
    return distances / SOUND_SPEED_CM * sample_rate


def relative_delays(arrivals, *, negative=False):
    arrivals = np.asarray(arrivals, dtype=float)
    # Mic 1 is our time zero, so the unknown time when the car sent the pulse cancels out.
    delays = arrivals - arrivals[..., :1]
    return -delays if negative else delays


def grid_points(bounds, step):
    axes = [np.arange(low, high + 1e-8, step) for low, high in bounds]
    return np.stack(np.meshgrid(*axes, indexing="ij"), axis=-1).reshape(-1, len(axes))


def refine_points(center, bounds, radius, step=0.5):
    # Keep the fine grid centered on the coarse point, including at a field edge.
    axes = []
    for coordinate, (low, high) in zip(center, bounds):
        axis = np.arange(coordinate - radius, coordinate + radius + 1e-8, step)
        # print(coordinate, radius, axis)
        axes.append(axis[(axis >= low) & (axis <= high)])
    return np.stack(np.meshgrid(*axes, indexing="ij"), axis=-1).reshape(-1, len(axes))


def best_point(points, expected, measured):
    measured = np.asarray(measured, dtype=float)
    if measured.shape != expected.shape[1:] or not np.isfinite(measured).all():
        raise ValueError("Supply one finite delay per anchor, in samples.")
    # Subtracting the measured delay vector compares it with every row of the grid. The
    # row with the smallest mismatch gives the position.
    index = np.argmin(np.linalg.norm(expected - measured, axis=1))
    # print(measured, expected[index], points[index])
    return tuple(map(float, points[index]))


def search_position(delays, anchors, sample_rate, bounds, *, negative=False, relative=True):
    """Search 2D or 3D coordinates using relative delays or anchored arrival times."""
    _, refined = search_steps(delays, anchors, sample_rate, bounds, negative=negative, relative=relative)
    return refined


def search_steps(delays, anchors, sample_rate, bounds, *, negative=False, relative=True):
    """Return the best coarse and fine grid points."""
    anchors = np.asarray(anchors, dtype=float)
    if anchors.ndim != 2 or anchors.shape[1] not in (2, 3) or anchors.shape[1] != len(bounds):
        raise ValueError("Search bounds must match the 2D or 3D anchor coordinates.")
    if not np.isfinite(anchors).all():
        raise ValueError("Anchor coordinates must be finite.")

    def expected(points):
        arrivals = travel_samples(points, anchors, sample_rate)
        if relative:
            return relative_delays(arrivals, negative=negative)
        return -arrivals if negative else arrivals

    step = 5
    coarse = grid_points(bounds, step)
    # print(bounds, step, coarse.shape)
    center = best_point(coarse, expected(coarse), delays)
    fine = refine_points(center, bounds, step)
    # print(center, fine.shape)
    return center, best_point(fine, expected(fine), delays)
