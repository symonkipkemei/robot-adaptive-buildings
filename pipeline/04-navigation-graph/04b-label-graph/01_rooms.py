"""04b step 1, rooms: the room each node stands in.

The smallest room whose footprint (01's spaces.json) covers the node in plan, if the node is between BELOW_FLOOR below
and ABOVE_FLOOR above that room's floor, so a Level 2 node never lands in the Level 1 room under it. The smallest wins
where two overlap (a cupboard drawn inside a hall). None for a doorway, an outdoor porch, or a seam between rooms.
Every step after asks "which room is this point in?" here instead of measuring: 04c's doors (a link inside one room
passes no door), street (it joins a node outside every room) and lifts (a stop is a node inside one), and 04d's
passage checks (a room that fails a class closes its links).

    room_finder(rooms) -> room_at(x, y, z): the id of the room a point stands in, or None
    footprint(room) -> its outline in plan, one polygon or several
"""

from shapely import STRtree
from shapely.geometry import Point, Polygon
from shapely.ops import unary_union

BELOW_FLOOR = 0.3        # m: a node this far below a room's floor still stands in it (finishes, thresholds)
ABOVE_FLOOR = 1.5        # m: and this far above it (a stair's first treads); more is the storey above


def footprint(room):
    """A room's footprint from spaces.json: one ring, or several for a room in pieces."""
    rings = [room["footprint"]] if isinstance(room["footprint"][0][0], (int, float)) else room["footprint"]
    return unary_union([Polygon([p[:2] for p in ring]) for ring in rings])


def room_of(x, y, z, rooms, shapes, tree):
    """The id of the smallest room covering the point at its height, or None."""
    p = Point(x, y)
    hits = [rooms[int(i)] for i in tree.query(p) if shapes[int(i)].covers(p)
            and -BELOW_FLOOR <= z - rooms[int(i)]["z"] <= ABOVE_FLOOR]
    return min(hits, key=lambda r: r["area"])["id"] if hits else None


def room_finder(rooms):
    """room_at(x, y, z): the id of the room the point stands in, or None, for spaces.json's rooms."""
    shapes = [footprint(r) for r in rooms]
    tree = STRtree(shapes)
    return lambda x, y, z: room_of(x, y, z, rooms, shapes, tree)
