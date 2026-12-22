"""D5 Door operation: opening, manual, automatic, automatic with an API, revolving, fire door.

A closed leaf stops every robot that can't open it. Recognised by: Every door, by how it opens. Merges F1, E6, F14
and F16 (framework v1.20, 2026-11-15).

Each passable door gets one class, the first that applies:

    opening      no leaf: a doorway, a recovered opening, a storefront panel (01's `opening`)
    revolving    OperationType says REVOLVING
    fire door    Pset_DoorCommon.FireRating, or "fire" in its name: self-closing unless held open on a release,
                 which no model records
    automatic    HasDrive is true; whether a robot can call it (an API) is the operator's to say, never the model's
    manual       HasDrive is false
    unknown      a leaf whose drive isn't recorded (HasDrive empty: every door in the 19 models)

Judged by O2's ability rule (framework v1.21): each class's door access against the door's class, as 00's lists. A
sensor-operated automatic door, and a leaf whose drive isn't recorded, are untested for every class.
"""

import re
from collections import Counter

from handlers.base import Check, Need, grade_ability
from handlers.horizontal.common import passable

FIRE = re.compile(r"fire", re.I)


def operation(d):
    """The door's class (see the module docstring)."""
    if d.get("opening"):
        return "opening"
    if "REVOLVING" in (d["operation"] or ""):
        return "revolving"
    if d["fire_rating"] or FIRE.search(d["name"] or ""):
        return "fire door"
    if d["has_drive"] is True:
        return "automatic"
    if d["has_drive"] is False:
        return "manual"
    return "unknown"


def evaluate(rule, ctx):
    doors = passable(ctx)
    res = grade_ability(rule, ctx, doors, operation, "door")
    res.counts["operations"] = dict(Counter(operation(d) for d in doors))
    res.summary += "; doors: " + ", ".join(f"{n} {k}" for k, n in Counter(operation(d) for d in doors).most_common())
    res.untested.append("whether an automatic door has a robot API, and whether a fire door is held open on a release, is never in a model")
    return res


NEEDS = (
    Need("door.passable", "05", "01's flag: not a fixed leaf or a hatch under 1.8 m"),
    Need("door.operation", "ifc", "IfcDoor.OperationType: swing, sliding, folding, revolving", required=False),
    Need("door.has_drive", "ifc", "Pset_DoorCommon.HasDrive", required=False),
    Need("door.fire_rating", "ifc", "Pset_DoorCommon.FireRating, or 'fire' in the door's name", required=False),
    Need("robot.door_access", "00", "open_only, manual (an arm) or api"),
)


CHECK = Check("D5", evaluate, needs=NEEDS)
