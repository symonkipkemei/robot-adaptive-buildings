"""L3 Clear space in front of the lift (m × m).

A robot needs room to wait at the lift. Recognised by: The clear floor area in front of each lift door.
"""

from handlers.base import Check, Need, grade
from utils import geometry as g
from handlers.vertical.common import no_lift


def evaluate(rule, ctx):
    def depth(d):
        sides = [(s, r) for s, r in ctx.door_sides(d) if r]
        if not sides:
            return None
        return max(g.clear_depth(ctx.free(r), (d["x"], d["y"]), d["normal"], s, 1.4) for s, r in sides)
    return grade(rule, ctx, ctx.lift_doors, depth, "clear depth in front of the lift (1.4 m wide)")


NEEDS = (
    Need("door.name", "05", "doors named as lift doors"),
    Need("door.normal", "ifc", "the door body's smallest rotated box, across its short side"),
    Need("room.footprint", "05", "IfcSpace footprints"),
    Need("furniture", "ifc", "IfcFurnishingElement bodies: obstacles on the floor", required=False),
)


CHECK = Check("L3", evaluate, needs=NEEDS, not_applicable=no_lift)
