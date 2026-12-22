"""M1 Ramp slope.

Steep ramps exceed what wheeled robots can climb. Recognised by: Every ramp.
"""

from handlers.base import Check, Need, grade
from handlers.vertical.common import slope_of


def no_ramp(ctx):
    return None if ctx.by_type("IfcRamp", "IfcRampFlight") else "no ramp in the model"


def evaluate(rule, ctx):
    items = [dict(id=f"#{e.id()}", storey=ctx._storey_of(float(v[:, 2].min())), slope=slope_of(v, f))
             for e, v, f in ctx.all_bodies("IfcRamp", "IfcRampFlight")]
    return grade(rule, ctx, items, lambda i: i["slope"], "ramp slope", unit="slope")


NEEDS = (
    Need("ramp", "ifc", "IfcRamp, IfcRampFlight bodies"),
    Need("robot.max_slope", "00", "the steepest slope it climbs", required=False),
)


CHECK = Check("M1", evaluate, needs=NEEDS, not_applicable=no_ramp)
