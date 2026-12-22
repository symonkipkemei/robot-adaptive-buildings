"""S2 Stair tread length (m).

Short treads leave no room for robot feet. Recognised by: Every stair flight.
"""

from handlers.base import Check, Need, grade
from handlers.vertical.common import no_stairs


def evaluate(rule, ctx):
    return grade(rule, ctx, ctx.flights, lambda f: f["tread"], "tread")


NEEDS = (
    Need("stair_flight", "ifc", "IfcStairFlight bodies"),
    Need("stair_flight.tread", "ifc", "TreadLength, attribute or Pset_StairFlightCommon"),
)


CHECK = Check("S2", evaluate, needs=NEEDS, not_applicable=no_stairs)
