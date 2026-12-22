"""D4 Pull-side clearance beside the latch (m).

Pulling a door open needs space beside the latch. Recognised by: The clear wall length beside the latch, on the side a door is pulled from.
"""

from handlers.base import Check, Need, Result, WARN


def evaluate(rule, ctx):
    return Result(WARN, "rule not written yet: latch-side clearance needs the wall beside each latch",
                  untested=["the latch-side clearance rule (ADA 404.2.4.1) is not written yet"])


NEEDS = (
    Need("door.handing", "ifc", "OperationType SINGLE_SWING_LEFT / _RIGHT"),
    Need("wall", "ifc", "IfcWall bodies beside the latch"),
)


CHECK = Check("D4", evaluate, needs=NEEDS)
