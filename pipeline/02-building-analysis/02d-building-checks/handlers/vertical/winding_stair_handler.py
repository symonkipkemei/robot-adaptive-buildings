"""S6 Varying treads: winders, curved flights.

Winders give uneven footing that robots handle badly. Recognised by: Every flight with winders or a curved plan.
"""


from handlers.base import Check, Need, grade_ability
from handlers.vertical.common import no_stairs




def evaluate(rule, ctx):
    """Each flight: winders where 02a finds them (a run with wedge-shaped treads), else straight treads. Against each climbing class's ability: winders are untested (no robot evidence)."""
    winding = {e for st in (ctx.elements or {}).get("stairs", []) for r in st["runs"] if r["winders"] for e in r["elements"]}
    return grade_ability(rule, ctx, ctx.flights, lambda f: "winders" if f["id"] in winding else "straight treads", "flight")


NEEDS = (
    Need("stair.type", "ifc", "IfcStair.PredefinedType"),
    Need("stair_flight", "ifc", "IfcStairFlight.PredefinedType", required=False),
    Need("stair.class", "06a", "each flight's winders, from its geometry"),
)


CHECK = Check("S6", evaluate, needs=NEEDS, not_applicable=no_stairs)
