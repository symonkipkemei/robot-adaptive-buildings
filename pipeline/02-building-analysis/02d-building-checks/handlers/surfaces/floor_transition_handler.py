"""F5 Floor transitions: carpet edges, rugs, material changes.

Carpet edges and rugs can snag or stop wheels. Recognised by: A change of floor finish across a route.
"""

from handlers.base import Check, Need, recorded
from utils import geometry as g


def evaluate(rule, ctx):
    """Floor transitions: rooms covered by more than one floor finish."""
    import ifcopenshell.util.element as ue
    finishes = []
    for e, v, f in ctx.bodies("IfcCovering"):
        if str(e.PredefinedType) == "FLOORING":
            m = ue.get_materials(e)
            finishes.append((g.footprint(v, f), float(v[:, 2].max()), ", ".join(x.Name for x in m if getattr(x, "Name", None)) or e.Name or ""))
    items = []
    for r in ctx.rooms:
        here = {name for fp, z, name in finishes if abs(z - r["z"]) < 0.3 and fp.intersection(r["poly"]).area > 0.1}
        if len(here) > 1:
            items.append(dict(id=r["id"], storey=r["storey"], finishes=sorted(here)))
    return recorded(items, lambda i: f"{len(i['finishes'])} finishes: {', '.join(i['finishes'])}", "rooms with a floor transition",
                    ["transitions at doors between rooms with different finishes aren't compared yet"])


NEEDS = (
    Need("floor_covering", "ifc", "IfcCovering FLOORING with its material"),
    Need("room.footprint", "05", "IfcSpace footprints"),
    Need("room.floor_z", "05", "IfcSpace floor level"),
)


CHECK = Check("F5", evaluate, needs=NEEDS)
