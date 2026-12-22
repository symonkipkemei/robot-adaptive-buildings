"""P5 Headroom along the route: under stairs, beams, ducts (m).

Low beams or stair undersides hit tall robots. Recognised by: The lowest element above each route: stair undersides, beams, ducts.
"""

from shapely import STRtree
from shapely.ops import unary_union

from handlers.base import Check, Finding, Need, PASS, Proposal, grade
from utils import geometry as g


HEADROOM = 2.03         # m: how high above a floor to look for anything overhead: above every robot class (00: tallest 1.69 m)


SLAB_AS_FLOOR = 1.0     # m: a slab whose top is less than this above a room's floor is floor, not overhead


OVERHEAD = ("IfcBeam", "IfcMember", "IfcStairFlight", "IfcSlab", "IfcCovering", "IfcFlowSegment", "IfcFlowFitting",
            "IfcRamp", "IfcRampFlight")


def evaluate(rule, ctx):
    """The lowest overhead element in each room: downward faces between 0.3 m and 2.03 m above its floor."""
    low, tops = [], {}
    for e, v, f in ctx.bodies(*OVERHEAD):
        tops[e.id()] = float(v[:, 2].max())
        for t, z in g.triangles(v, f, "down"):
            low.append((t, z, e))
    tree = STRtree([t for t, _, _ in low]) if low else None
    items = []
    for r in ctx.rooms:
        hits = [low[i] for i in tree.query(r["poly"])] if tree is not None else []
        # A slab whose top is under a metre above the floor is a floor (a raised platform, Building K's split level), not overhead.
        hits = [(t, z, e) for t, z, e in hits if r["z"] + 0.3 < z < r["z"] + HEADROOM and t.intersection(r["poly"]).area > 0.02
                and not (e.is_a("IfcSlab") and tops[e.id()] < r["z"] + SLAB_AS_FLOOR)]
        if hits:
            area = unary_union([t.intersection(r["poly"]) for t, _, _ in hits]).area
            t, z, e = min(hits, key=lambda h: h[1])
            items.append(dict(id=r["id"], storey=r["storey"], headroom=round(z - r["z"], 2), area=round(area, 2),
                              what=f"{e.is_a()} {e.Name or ''}".strip()))
    res = grade(rule, ctx, items, lambda i: i["headroom"], "headroom")
    for i in items:
        res.findings.append(Finding(f"{i['area']} m² under {i['what']}", i["id"], i["storey"], i["area"], verdict="info"))
    fails = {}
    for f in res.findings:
        if f.against and f.against.startswith("robot."):
            fails.setdefault(f.element, set()).add(f.against)
    res.proposals += [Proposal(f"enclose or guard the {i['area']} m² under {i['what']} (lowest {i['headroom']:.2f} m)",
                               i["id"], for_=sorted(fails[i["id"]])) for i in items if i["id"] in fails]
    res.counts["rooms"] = len(ctx.rooms)
    if not items:
        res.status, res.summary = PASS, f"no room has an element lower than {HEADROOM} m overhead"
    return res


NEEDS = (
    Need("slab", "ifc", "IfcSlab undersides"),
    Need("overhead_element", "ifc", "beams, members, ceilings, ducts and pipes", required=False),
    Need("stair_flight", "ifc", "stair undersides", required=False),
    Need("room.footprint", "05", "IfcSpace footprints"),
    Need("room.floor_z", "05", "IfcSpace floor level"),
)


CHECK = Check("P5", evaluate, needs=NEEDS)
