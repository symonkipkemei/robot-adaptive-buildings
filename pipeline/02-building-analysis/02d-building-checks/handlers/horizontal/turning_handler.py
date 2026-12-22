"""P2 Turning space at doors and dead ends.

A robot must turn around at doors and where a corridor ends. Recognised by: The largest clear circle beside each side
of each door, and at the closed end of each dead-end corridor (a circulation space with one way in that serves no unit
and holds no stair). Merges S2 and F33 (framework v1.23, 2026-11-15).
"""

from shapely.geometry import Point

from handlers.base import Check, Need, grade
from utils import geometry as g
from handlers.horizontal.common import door_items, passable

DEAD_END_REACH = 1.5     # m: how far from a dead end's closed end the circle's centre may sit


def dead_ends(ctx):
    """[{id, storey, room, end}]: each circulation space with one way in from other common space, no unit's front door
    and no stair, with its closed end: the point of its outline farthest from that way in."""
    doors = passable(ctx)
    front = {d for z in (ctx.zones or {}).get("zones", []) for d in z.get("front_doors", [])}
    common = {r["id"] for r in ctx.corridors}
    stairs = [f["footprint"] for f in ctx.flights]
    out = []
    for r in ctx.corridors:
        here = [d for d in doors if r["id"] in d["rooms"]]
        ways = [d for d in here if d["cls"] in ("entrance", "fire escape") or set(d["rooms"]) - {r["id"]} & common]
        if len(ways) != 1 or any(d["id"] in front for d in here) or any(s.intersects(r["poly"]) for s in stairs):
            continue
        way = Point(ways[0]["x"], ways[0]["y"])
        end = max((Point(c) for p in getattr(r["poly"], "geoms", [r["poly"]]) for c in p.exterior.coords), key=way.distance)
        out.append(dict(id=r["id"], storey=r["storey"], room=r, end=end))
    return out


def evaluate(rule, ctx):
    free = {}
    space = lambda room: free.setdefault(room["id"], ctx.free(room))
    at_doors = [i | dict(where="door") for i in door_items(ctx, passable(ctx))]
    at_ends = [i | dict(where="dead end") for i in dead_ends(ctx)]

    def circle(i):
        if i["where"] == "door":
            return g.turning_diameter(space(i["room"]), g.side_point((i["door"]["x"], i["door"]["y"]), i["door"]["normal"], i["sign"]))
        return g.turning_diameter(space(i["room"]), i["end"], reach=DEAD_END_REACH)

    res = grade(rule, ctx, at_doors + at_ends, circle, "turning circle")
    res.counts.update(door_sides=len(at_doors), dead_ends=len(at_ends))
    if not ctx.zones:
        res.untested.append("02c's zones are missing, so a dead end can't be told from a unit's hall")
    return res


NEEDS = (
    Need("door.passable", "05", "01's flag: not a fixed leaf or a hatch under 1.8 m"),
    Need("door.normal", "ifc", "the door body's smallest rotated box, across its short side"),
    Need("door.class", "06a", "entrance, fire escape, internal, cupboard"),
    Need("room.footprint", "05", "IfcSpace footprints"),
    Need("room.floor_z", "05", "IfcSpace floor level"),
    Need("room.shape", "06b", "circulation or room, from compactness"),
    Need("zone.front_doors", "06c", "each flat's front door", required=False),
    Need("stair_flight", "ifc", "IfcStairFlight bodies", required=False),
    Need("furniture", "ifc", "IfcFurnishingElement bodies: obstacles on the floor", required=False),
    Need("robot.turning_diameter", "00", "the footprint's diagonal: turning on the spot"),
)


CHECK = Check("P2", evaluate, needs=NEEDS)
