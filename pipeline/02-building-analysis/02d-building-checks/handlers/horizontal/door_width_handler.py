"""D1 Door clear width (m).

Too narrow a door stops a robot outright. Recognised by: Every door.
"""

from handlers.base import Check, Need, grade
from handlers.horizontal.common import passable


def evaluate(rule, ctx):
    return grade(rule, ctx, passable(ctx), lambda d: d["clear"], "clear width")


NEEDS = (
    Need("door.passable", "05", "01's flag: not a fixed leaf or a hatch under 1.8 m"),
    Need("door.clear_width", "05", "IfcDoor.OverallWidth − 0.075 (O1 §4.5)"),
    Need("robot.width", "00", "body width + 0.05 m a side", required=False),
)


CHECK = Check("D1", evaluate, needs=NEEDS)
