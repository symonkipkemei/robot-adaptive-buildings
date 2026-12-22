"""The little geometry step 03 needs to join its inputs: storey levels, room footprints, a room at a point, stair ends.

Nothing is measured here (02 measured it); this only places 02's elements on 01's storeys and rooms.
"""

import statistics
from collections import defaultdict

from shapely.geometry import MultiPolygon, Point, Polygon

STOREY_SNAP = 0.6    # m: a stair end within this of a storey's floor joins that storey. Building A's storeys are
                     # 3.05 m apart and its stair ends sit 0.2-0.5 m off the rooms' median z (finishes, landings)
ROOM_REACH = 0.3     # m: a stair end this far outside every room footprint still counts as in the nearest one
LEVEL_TOL = 0.3      # m: a room's floor this close to the height a stair end lands at is the floor it lands on
# No reach further than ROOM_REACH: a stair end joins the room it stands in, never one behind a wall. LANDING_REACH
# (1.2 m) let Building A's #502, which climbs inside the corridor R32 onto a raised part Revit drew as R32, join R183
# 0.95 m away through R32's wall, skipping the door D1014 that is the way into R183 (user, 2026-12-07: a route from
# one space to another goes through a door or an opening). Both its ends are now in R32, a selfLoop.


def storey_levels(rooms):
    """{storey: floor level, m}: the median of its rooms' z, not IfcBuildingStorey.Elevation, which 01 doesn't
    export and which Revit sets to the level line rather than the finished floor."""
    by_storey = defaultdict(list)
    for r in rooms:
        by_storey[r["storey"]].append(r["z"])
    return {s: round(statistics.median(zs), 3) for s, zs in by_storey.items()}


def storey_at(storeys, z):
    """The storey whose floor is at or just below z (within STOREY_SNAP above it counts as that floor)."""
    below = [(sz, s) for s, sz in storeys.items() if sz <= z + STOREY_SNAP]
    return max(below)[1] if below else min((sz, s) for s, sz in storeys.items())[1]


def footprint(points):
    """A shapely footprint from 01's form: one ring of points, or a list of rings for a room in pieces."""
    if isinstance(points[0][0], list):
        return MultiPolygon([Polygon(ring) for ring in points])
    return Polygon(points)


def room_at(footprints, storey, x, y, z=None):
    """The id of the room on storey whose footprint holds (x, y), or the nearest within ROOM_REACH, or None.
    With z (the floor height the point stands on), a room within ROOM_REACH whose floor is within LEVEL_TOL of z wins;
    else the nearest within ROOM_REACH at any height. footprints: {room id: (storey, footprint, floor z)}."""
    p = Point(x, y)
    near = [(poly.distance(p), rid, rz) for rid, (s, poly, rz) in footprints.items() if s == storey]
    if z is not None:
        hit = [(d, rid) for d, rid, rz in near if abs(rz - z) <= LEVEL_TOL and d <= ROOM_REACH]
        if hit:
            return min(hit)[1]
    near = [(d, rid) for d, rid, _ in near if d <= ROOM_REACH]
    return min(near)[1] if near else None


def stair_ends(stair):
    """((x, y, z) of its foot, (x, y, z) of its head): the start of its first run and the end of its last."""
    first, last = stair["runs"][0], stair["runs"][-1]
    return (*first["start"], first["from_z"]), (*last["end"], last["to_z"])


def riser(run):
    """A run's riser height, m: the rise between its first and last tread over the risers between them; 0 for one tread."""
    return (run["to_z"] - run["from_z"]) / (run["treads"] - 1) if run["treads"] > 1 else 0.0


def landing_levels(stair):
    """(foot floor z, head floor z): the floors a stair's ends land on, one riser below its first tread and one above
    its last (02a's from_z and to_z are the first and last treads, not the floors)."""
    first, last = stair["runs"][0], stair["runs"][-1]
    return first["from_z"] - riser(first), last["to_z"] + riser(last)
