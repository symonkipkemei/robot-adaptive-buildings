"""D2 Clear floor space in front of and behind a door (m).

A robot needs room to approach and pass doors. Recognised by: The clear floor area on each side of a door, up to the nearest wall or obstacle.
"""

from handlers.base import Check, Need, grade
from utils import geometry as g
from handlers.horizontal.common import door_items, passable


def evaluate(rule, ctx):
    doors = passable(ctx)
    items = door_items(ctx, doors)
    free = {}
    res = grade(rule, ctx, items, lambda i: g.clear_depth(free.setdefault(i["room"]["id"], ctx.free(i["room"])),
                                                         (i["door"]["x"], i["door"]["y"]), i["door"]["normal"], i["sign"],
                                                         i["door"]["clear"]), "clear depth",
                extra=lambda i: g.swing(i["door"], i["door"]["normal"], i["sign"]))
    # The leaf's swing is added for the classes that open doors (00: plus swing), only on the side 02a says it opens
    # into; a door 02a can't orient keeps it on both sides (the strict option).
    loose = sorted({i["door"]["id"] for i in items if g.strict(i["door"])})
    if loose:
        res.untested.append(f"{len(loose)} doors' swing not recorded (no OperationType): added on every side ({', '.join(loose[:8])})")
    no_normal = [d["id"] for d in doors if not d["normal"]]
    if no_normal:
        res.untested.append(f"{len(no_normal)} doors have no plan normal: {', '.join(no_normal[:10])}")
    return res


NEEDS = (
    Need("door.passable", "05", "01's flag: not a fixed leaf or a hatch under 1.8 m"),
    Need("door.clear_width", "05", "IfcDoor.OverallWidth − 0.075 (O1 §4.5)"),
    Need("door.orientation", "06a", "each leaf's opening vector: its swing counts only on the side it opens into", required=False),
    Need("door.normal", "ifc", "the door body's smallest rotated box, across its short side"),
    Need("room.footprint", "05", "IfcSpace footprints"),
    Need("room.floor_z", "05", "IfcSpace floor level"),
    Need("furniture", "ifc", "IfcFurnishingElement bodies: obstacles on the floor", required=False),
)


CHECK = Check("D2", evaluate, needs=NEEDS)
