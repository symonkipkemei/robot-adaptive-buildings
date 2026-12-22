"""D3 Vestibules: two doors in series, and the space between (m).

Two doors close together trap a robot between them. Recognised by: A small room with exactly two doors in line, one of them a building entrance.
"""

import numpy as np

from handlers.base import Check, Need, PASS, Result, grade
from handlers.horizontal.common import passable
from utils import geometry as g


def evaluate(rule, ctx):
    """A vestibule: a room with exactly two passable doors, one of them an entrance. Judged on the distance
    between its doors against each class's limit (00): its depth plus margin, plus the swing for a class that opens
    the doors itself; a class that needs them open finds both open. The swing is the larger of the two doors' leaves
    that open into the vestibule (02a's orientation); a door 02a can't orient, or whose vestibule side isn't found,
    adds its full width."""
    entrances = {d["id"] for d in ctx.doors if d["cls"] == "entrance"}
    by_room = {}
    for d in passable(ctx):
        for rid in d["rooms"]:
            by_room.setdefault(rid, []).append(d)
    items = []
    for rid, ds in by_room.items():
        if len(ds) == 2 and {d["id"] for d in ds} & entrances:
            a, b = ds
            items.append(dict(id=rid, storey=a["storey"], gap=float(np.hypot(a["x"] - b["x"], a["y"] - b["y"])),
                              swing=max(into(ctx, a, rid), into(ctx, b, rid)), doors=[a["id"], b["id"]]))
    if not items:
        return Result(PASS, "no vestibule (a room with two doors, one an entrance)", counts=dict(population=0))
    res = grade(rule, ctx, items, lambda i: i["gap"], "door spacing", extra=lambda i: i["swing"])
    loose = sorted({d for i in items for d in i["doors"] if g.strict(next(x for x in ctx.doors if x["id"] == d))})
    if loose:
        res.untested.append(f"{len(loose)} doors' swing not recorded (no OperationType): added on every side ({', '.join(loose)})")
    return res


def into(ctx, door, rid):
    """The swing door adds inside room rid: its leaves opening toward that side, or its full width if the side isn't found."""
    signs = [s for s, r in ctx.door_sides(door) if r and r["id"] == rid]
    return g.swing(door, door["normal"], signs[0]) if signs else door["overall"]


NEEDS = (
    Need("door.passable", "05", "01's flag: not a fixed leaf or a hatch under 1.8 m"),
    Need("door.rooms", "05", "the rooms within 0.3 m of each door"),
    Need("door.class", "06a", "entrance, fire escape, internal, cupboard"),
    Need("door.overall_width", "05", "IfcDoor.OverallWidth: the leaf's swing where 02a can't orient a door"),
    Need("door.orientation", "06a", "each leaf's opening vector: its swing counts only on the side it opens into", required=False),
    Need("robot.depth", "00", "body depth", required=False),
)


CHECK = Check("D3", evaluate, needs=NEEDS)
