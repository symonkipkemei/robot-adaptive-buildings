"""S4 Stair width and landing size (m).

Narrow stairs and landings leave no room to turn. Recognised by: The clear width of each flight and the depth of each landing.
"""

from handlers.base import Check, Need, grade
from utils import geometry as g
from handlers.vertical.common import no_stairs


def evaluate(rule, ctx):
    res = grade(rule, ctx, ctx.flights, lambda f: round(g.rect_sides(f["footprint"])[1], 3), "flight width")
    res.untested.append("landing depth is not measured")
    return res


NEEDS = (
    Need("stair_flight", "ifc", "IfcStairFlight bodies"),
)


CHECK = Check("S4", evaluate, needs=NEEDS, not_applicable=no_stairs)
