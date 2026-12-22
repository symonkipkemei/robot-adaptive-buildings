"""P3 Threshold height (mm).

Raised thresholds can stop small wheels. Recognised by: Every door threshold.

Measured two ways (user, 2026-11-15), the first that a door has:

    recorded   IfcDoorLiningProperties.ThresholdThickness, on the door or its type: what the model says the sill is
    measured   the door's foot (05: the lowest point of its body, or of the hole it fills) above the higher floor
               beside it (01's room floors): a sill or curb in the geometry

No model records the first (0 of 1,430 linings across the 19 buildings), so the second carries the check. It can't
tell a real sill from a floor finish the model leaves out: on Building A the floors are bare slabs and 53 doors stand
25-76 mm above them, in whole inches (1", 2", 3"), as doors placed at a finished floor would. A raised foot is
therefore judged, and named in `untested` to be confirmed on a survey or the drawings.
"""

from handlers.base import Check, Need, grade
from handlers.horizontal.common import passable

FLUSH = 0.005   # m: a door foot within this of the floor is flush (rounding in the export)


def items(ctx):
    out = []
    for d in passable(ctx):
        floors = [ctx.room[r]["z"] for r in d["rooms"] if r in ctx.room and ctx.room[r]["z"] is not None]
        if d["threshold"] is not None:
            out.append(dict(id=d["id"], storey=d["storey"], height=d["threshold"], how="recorded"))
        elif floors and d.get("z") is not None:
            rise = d["z"] - max(floors)
            out.append(dict(id=d["id"], storey=d["storey"], height=round(max(rise, 0.0) if rise > FLUSH else 0.0, 3), how="measured"))
    return out


def evaluate(rule, ctx):
    found = items(ctx)
    res = grade(rule, ctx, found, lambda i: i["height"], "threshold")
    raised = [i["id"] for i in found if i["how"] == "measured" and i["height"] > 0]
    recorded = sum(1 for i in found if i["how"] == "recorded")
    res.counts.update(recorded=recorded, measured=len(found) - recorded, raised=len(raised))
    if raised:
        res.untested.append(f"{len(raised)} doors stand above the floor beside them: a sill, or a floor finish the model leaves out "
                            f"(no floor covering is modelled); confirm on a survey or the drawings: {', '.join(raised[:12])}"
                            + (" …" if len(raised) > 12 else ""))
    missing = len(passable(ctx)) - len(found)
    if missing:
        res.untested.append(f"{missing} doors have no threshold recorded and no room floor beside them")
    return res


NEEDS = (
    Need("door.passable", "05", "01's flag: not a fixed leaf or a hatch under 1.8 m"),
    Need("door.threshold", "ifc", "IfcDoorLiningProperties.ThresholdThickness: recorded, where a model has it", required=False),
    Need("door.foot_z", "05", "the door's foot: the lowest point of its body, or of the hole it fills"),
    Need("door.rooms", "05", "the rooms within 0.3 m of each door"),
    Need("room.floor_z", "05", "IfcSpace floor level"),
    Need("robot.max_step", "00", "the highest step it climbs", required=False),
)


CHECK = Check("P3", evaluate, needs=NEEDS)
