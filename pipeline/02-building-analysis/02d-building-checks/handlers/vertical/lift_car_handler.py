"""L4 Lift car interior, W × D (m).

The car must hold the robot and passengers. Recognised by: Every lift car.
"""

from handlers.base import Check, Need, grade
from utils import geometry as g
from handlers.vertical.common import no_lift


def evaluate(rule, ctx):
    items = []
    for e in ctx.lifts:
        m = ctx.mesh(e)
        if m:
            long, short = g.rect_sides(g.hull(m[0]))
            items.append(dict(id=f"#{e.id()}", storey=None, size=[round(long, 2), round(short, 2)]))
    return grade(rule, ctx, items, lambda i: i["size"], "car (W x D)")


NEEDS = (
    Need("lift", "ifc", "IfcTransportElement ELEVATOR body"),
)


CHECK = Check("L4", evaluate, needs=NEEDS, not_applicable=no_lift)
