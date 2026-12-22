"""S7 Door swinging over a stair landing.

A door swinging onto a landing blocks the robot. Recognised by: A door whose swing overlaps a stair landing.
"""

from shapely.geometry import Point

from shapely.ops import unary_union

from handlers.base import Check, Need, grade
from utils import geometry as g
from handlers.vertical.common import no_stairs


def evaluate(rule, ctx):
    """Each door at a stair's head or foot: the clear depth of the landing in front of it, on the side the stair is on
    (the stair room's floor less the flights' footprints), against each climbing class's limit (depth + margin + the
    door's swing where 02a says it opens onto the landing, or can't tell)."""
    items = []
    for d in ctx.doors:
        if not d["passable"] or not d["normal"]:
            continue
        p = Point(d["x"], d["y"])
        near = [f for f in ctx.flights if min(abs(f["zmin"] - d["z"]), abs(f["zmax"] - d["z"])) < 0.3 and f["footprint"].distance(p) < d["overall"]]
        if not near:
            continue
        sides = [(s, r) for s, r in ctx.door_sides(d) if r and any(f["footprint"].intersects(r["poly"]) for f in ctx.flights)]
        if not sides:
            items.append(dict(id=d["id"], storey=d["storey"], depth=None))
            continue
        sign, room = sides[0]
        flights = unary_union([f["footprint"] for f in ctx.flights if f["footprint"].intersects(room["poly"])])
        landing = ctx.free(room).difference(flights)
        items.append(dict(id=d["id"], storey=d["storey"], depth=g.clear_depth(landing, (d["x"], d["y"]), d["normal"], sign, d["clear"]),
                          swing=g.swing(d, d["normal"], sign), strict=g.strict(d)))
    res = grade(rule, ctx, items, lambda i: i["depth"], "landing depth", extra=lambda i: i.get("swing", 0.0))
    loose = [i["id"] for i in items if i.get("strict")]
    if loose:
        res.untested.append(f"{len(loose)} doors' swing not recorded (no OperationType): added on every side ({', '.join(loose)})")
    return res

NEEDS = (
    Need("door.passable", "05", "01's flag: not a fixed leaf or a hatch under 1.8 m"),
    Need("door.overall_width", "05", "IfcDoor.OverallWidth: the leaf's swing where 02a can't orient a door"),
    Need("door.orientation", "06a", "each leaf's opening vector: its swing counts only on the side it opens into", required=False),
    Need("stair_flight", "ifc", "IfcStairFlight bodies"),
    Need("door.normal", "ifc", "the door body's smallest rotated box, across its short side"),
    Need("room.footprint", "05", "IfcSpace footprints"),
    Need("robot.depth", "00", "body depth: the landing a climbing class stands on", required=False),
)


CHECK = Check("S7", evaluate, needs=NEEDS, not_applicable=no_stairs)
