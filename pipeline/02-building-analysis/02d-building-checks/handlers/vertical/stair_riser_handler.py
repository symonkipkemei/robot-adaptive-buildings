"""S1 Stair riser height (m).

Riser height decides which legged robots can climb. Recognised by: Every stair flight.
"""

from handlers.base import Check, Finding, Need, grade
from handlers.vertical.common import no_stairs


def landing_steps(ctx):
    """A stepped landing's step (02a: a landing on two levels), as a riser: a step in the middle of a turn."""
    return [dict(id=f"{l['element']}/landing step", storey=ctx._storey_of(min(l["levels"])), riser=l["step"])
            for st in (ctx.elements or {}).get("stairs", []) for l in st["landings"] if l["step"]]


def evaluate(rule, ctx):
    steps = landing_steps(ctx)
    res = grade(rule, ctx, ctx.flights + steps, lambda f: f["riser"], "riser")
    for s in steps:
        res.findings.append(Finding(f"a {s['riser']:.2f} m step on a landing where the stair turns", s["id"], s["storey"],
                                    s["riser"], verdict="info"))
    walkers = [r["label"] for r in ctx.robots.values() if not r["climbs_stairs"]]
    res.findings.append(Finding(f"every stair stops the classes that don't climb: {', '.join(walkers)}", verdict="info"))
    return res


NEEDS = (
    Need("stair_flight", "ifc", "IfcStairFlight bodies"),
    Need("stair_flight.riser", "ifc", "RiserHeight, or the flight's rise over NumberOfRisers"),
    Need("robot.max_riser", "00", "the highest riser it climbs", required=False),
    Need("stair.class", "06a", "each stair's landings: a stepped landing's step is a riser", required=False),
)


CHECK = Check("S1", evaluate, needs=NEEDS, not_applicable=no_stairs)
