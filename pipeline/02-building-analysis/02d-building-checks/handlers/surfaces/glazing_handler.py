"""W1 Glazing on the route: glass doors, partitions, curtain walls.

Lidar sees through glass and may drive into it. Recognised by: Glass doors, glazed partitions and curtain walls along a route.
"""

import re

from handlers.base import Check, Need, grade_ability


GLASS = re.compile(r"glass|glaz", re.I)


FULL_HEIGHT = 0.3       # m: a window whose sill is within this of its storey's floor is full-height glazing


def evaluate(rule, ctx):
    items = [dict(id=f"#{e.id()}", storey=None, what=f"curtain wall {e.Name or ''}") for e in ctx.by_type("IfcCurtainWall")]
    items += [dict(id=d["id"], storey=d["storey"], what=f"glazed door {d['name']}") for d in ctx.doors if GLASS.search(d["name"] or "")]
    for e, v, f in ctx.bodies("IfcWindow"):
        zmin = float(v[:, 2].min())
        storey = ctx._storey_of(zmin)
        if storey and zmin - ctx.storeys[storey] < FULL_HEIGHT:
            items.append(dict(id=f"#{e.id()}", storey=storey, what=f"full-height window {e.Name or ''}"))
    res = grade_ability(rule, ctx, items, lambda i: "glazing", "glazed element")
    res.untested.append("glazed partitions modelled as walls with a glass material aren't found")
    return res


NEEDS = (
    Need("curtain_wall", "ifc", "IfcCurtainWall", required=False),
    Need("door.name", "05", "doors named glass or glazed"),
    Need("window", "ifc", "IfcWindow bodies: full-height glazing", required=False),
    Need("storeys", "05", "storey elevations"),
    Need("robot.detects_glass", "00", "whether the class's robots detect glass (catalogue)", required=False),
)


CHECK = Check("W1", evaluate, needs=NEEDS)
