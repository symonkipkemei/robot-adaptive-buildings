"""E4 Space outside each unit door, to wait or leave a parcel (m).

The robot needs space to wait or leave parcels. Recognised by: The clear floor area outside each unit door.
"""

from handlers.base import Check, Need, grade
from utils import geometry as g
from handlers.entrances.common import front_doors


def evaluate(rule, ctx):
    """The clear depth outside each unit's front door, on the side that isn't the unit; for the classes that open doors
    (00: plus swing), plus the leaf's swing where 02a says it opens into that side (or can't tell)."""
    in_zone = {rid: z["id"] for z in ctx.zones["zones"] for rid in z["rooms"]}

    def outside(d):
        sides = [(s, r) for s, r in ctx.door_sides(d) if r and r["id"] not in in_zone]
        return sides[0] if sides else (None, None)

    def depth(d):
        s, r = outside(d)
        return None if r is None else g.clear_depth(ctx.free(r), (d["x"], d["y"]), d["normal"], s, d["clear"])

    def swing(d):
        s, _ = outside(d)
        return d["overall"] if s is None else g.swing(d, d["normal"], s)

    doors = front_doors(ctx)
    res = grade(rule, ctx, doors, depth, "clear depth outside the unit door", extra=swing)
    loose = [d["id"] for d in doors if g.strict(d)]
    if loose:
        res.untested.append(f"{len(loose)} doors' swing not recorded (no OperationType): added on every side ({', '.join(loose[:8])})")
    return res


NEEDS = (
    Need("zone.front_doors", "06c", "each flat's front door"),
    Need("door.orientation", "06a", "each leaf's opening vector: its swing counts only on the side it opens into", required=False),
    Need("door.normal", "ifc", "the door body's smallest rotated box, across its short side"),
    Need("room.footprint", "05", "IfcSpace footprints"),
    Need("furniture", "ifc", "IfcFurnishingElement bodies: obstacles on the floor", required=False),
)


CHECK = Check("E4", evaluate, needs=NEEDS)
