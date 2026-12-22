"""M2 Floor slope on routes.

Sloped floors strain motors and make robots slip. Recognised by: Floor surfaces on a route that slope.
"""

import numpy as np

from shapely.geometry import Point

from handlers.base import Check, Need, PASS, Result, grade
from handlers.vertical.common import slope_of


DRAINAGE = 1 / 48       # slopes this gentle are falls to a drain, not a slope to judge


def evaluate(rule, ctx):
    """Sloping floors: slab top faces over a room, at its floor level, steeper than a drainage fall."""
    items = []
    for e, v, f in ctx.bodies("IfcSlab"):
        centres = v[f].mean(axis=1)                         # each face's centroid
        under_rooms = [face for face, (x, y, z) in zip(f, centres)
                       if (r := ctx.room_at(Point(x, y), z)) and abs(r["z"] - z) < 0.3]
        s = slope_of(v, np.array(under_rooms)) if under_rooms else 0.0
        if s > DRAINAGE:
            items.append(dict(id=f"#{e.id()}", storey=ctx._storey_of(float(v[:, 2].max())), slope=s, name=e.Name or ""))
    if not items:
        return Result(PASS, "no floor under a room slopes more than 1:48", counts=dict(population=0),
                      untested=["outdoor floors and floors with no room over them aren't checked"])
    return grade(rule, ctx, items, lambda i: i["slope"], "floor slope", unit="slope")


NEEDS = (
    Need("slab", "ifc", "IfcSlab top faces"),
    Need("room.footprint", "05", "IfcSpace footprints"),
    Need("room.floor_z", "05", "IfcSpace floor level"),
)


CHECK = Check("M2", evaluate, needs=NEEDS)
