"""P6 Door height (m).

Low doors stop tall robots and their payloads. Recognised by: Every door.
"""

from handlers.base import Check, Need, grade
from handlers.horizontal.common import passable


def evaluate(rule, ctx):
    return grade(rule, ctx, passable(ctx), lambda d: d["height"], "door height")


NEEDS = (
    Need("door.passable", "05", "01's flag: not a fixed leaf or a hatch under 1.8 m"),
    Need("door.height", "ifc", "IfcDoor.OverallHeight"),
    Need("robot.height", "00", "body height"),
)


CHECK = Check("P6", evaluate, needs=NEEDS)
