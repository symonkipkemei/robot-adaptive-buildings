"""Helpers shared by two or more vertical handlers."""

import math
import numpy as np

from utils import geometry as g


def no_stairs(ctx):
    return None if ctx.flights else "no stair flight in the model"


def no_lift(ctx):
    return None if ctx.lift_doors or ctx.lifts else "no lift: no lift element, and no door named as a lift door"


def slope_of(v, faces):
    """The steepest walkable (upward) face's slope, rise over run."""
    worst = 0.0
    for a, b, c in faces:
        p = v[[a, b, c]]
        n = np.cross(p[1] - p[0], p[2] - p[0])
        length = np.linalg.norm(n)
        if length > 1e-9 and n[2] / length > g.UP:
            worst = max(worst, math.hypot(n[0], n[1]) / abs(n[2]))
    return round(worst, 4)
