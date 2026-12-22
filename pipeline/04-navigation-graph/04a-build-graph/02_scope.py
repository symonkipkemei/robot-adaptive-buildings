"""04a step 2, scope: what the graph is built on. The free floor cut to the circulation.

Jabi: no need to build the graph over the whole floor. The scope is the common rooms 02c marks (corridors, halls,
stairs, lifts, the entrance), each grown ROOM_GROW so the floor at the wall line is kept, plus a **door box** across
each door that opens off them: the door's overall width wide and DOOR_DEPTH each side, so a flat is reached up to its
front door and its threshold. Everything inside the flats is left out. Clearance is still measured to the free floor's
own edges (step 1), never to the cut, so a door box's edge inside a flat is not a wall.

    common_rooms(case) -> ([common room], [door off one], {id: room})
    per_level(common, doors, levels) -> per level: ([its common rooms], [its doors]); a door on the nearest level
    scope(level, rooms, doors) -> (free floor, scope area, walls)
"""

import json
import sys
from pathlib import Path

import numpy as np
import shapely
from shapely.ops import unary_union

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parents[1]))                   # pipeline/: pipeline_outputs
from pipeline_outputs import outputs  # noqa: E402

DOOR_DEPTH = 0.5         # m: a door's box reaches this far each side of its centre, through the wall and into the room
ROOM_GROW = 0.05         # m: footprints grown this much so floor right at the wall line is kept
ROOM_LEVEL = 0.5         # m: a room belongs to a level within this height of it


def rings(room):
    fp = room["footprint"]
    return [fp] if isinstance(fp[0][0], (int, float)) else fp


def room_shape(room):
    return unary_union([shapely.Polygon(r).buffer(0) for r in rings(room) if len(r) >= 3])


def door_box(d, depth=DOOR_DEPTH):
    """A rectangle across the door: its overall width along the wall, `depth` each side through it."""
    nx_, ny_ = d["normal"]
    tx, ty = -ny_, nx_
    w, h = d["overall"] / 2, depth
    c = np.array([d["x"], d["y"]])
    return shapely.Polygon([c + w * np.array([tx, ty]) * s + h * np.array([nx_, ny_]) * t
                            for s, t in ((-1, -1), (1, -1), (1, 1), (-1, 1))])


def common_rooms(case):
    """The common rooms 02c marks, the doors off them, and every room: ([room], [door], {id: room})."""
    spaces = json.load(open(outputs("01-building-data/shared/data-assets") / case / "spatial" / "spaces.json"))
    common = set(json.load(open(outputs("02-building-analysis/02c-zone-classification") / case / "zones.json"))["common"])
    rooms = {r["id"]: r for r in spaces["rooms"]}
    doors = [d for d in spaces["doors"] if set(d.get("rooms") or []) & common]
    return [rooms[r] for r in sorted(common)], doors, rooms


def per_level(common, doors, lvs):
    """Per level: ([its common rooms], [the doors off them]). A room is on a level within ROOM_LEVEL of its height that
    its footprint touches; a door on the one of its rooms' levels nearest its own height, so it is mapped once."""
    rooms_of = [[r for r in common if abs(r["z"] - L["z"]) <= ROOM_LEVEL and room_shape(r).intersects(unary_union(L["polys"]))]
                for L in lvs]
    home = {}
    for d in doors:
        options = [k for k, here in enumerate(rooms_of) if set(d["rooms"]) & {r["id"] for r in here}]
        if options:
            home[d["id"]] = min(options, key=lambda k: abs(lvs[k]["z"] - d["z"]))
    return [(here, [d for d in doors if home.get(d["id"]) == k]) for k, here in enumerate(rooms_of)]


def scope(L, rooms_here, doors_here):
    """Step 2 on one level: its free floor cut to its common rooms and a box across each door off them.
    Returns (floor, area, walls): walls are the free floor's own edges, so clearance is to real walls, never to the cut.
    """
    floor = unary_union(L["polys"])
    mask = unary_union([room_shape(r).buffer(ROOM_GROW) for r in rooms_here] + [door_box(d) for d in doors_here])
    return floor, floor.intersection(mask).buffer(0), floor.boundary
