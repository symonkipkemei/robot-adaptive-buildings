"""04c step 5, lifts: each lift's stops joined across the storeys.

A lift door is 02a's "lift" class, or a door named as one. Doors are one lift's stops when the lift rooms they open into
overlap in plan by half (the shaft, stacked); a door with no lift room among its rooms falls back to doors stacked
within LIFT_REACH in plan. A stop is the medial-axis node inside a room (04b), within ENTRY_REACH of the door on its
storey, nearest the door among those the widest class fits: not the door node, since the shaft has no floor. A lift
with two stops or more gets a link of kind "lift" between every pair, and every link gets the lift field: the lift's
index for those, None for the rest.

Until 2026-12-12 the doors were grouped by position alone and had to have a door node (step 3). A shaft entered from
another face on one floor (41's top floor 2.1 m off, 114's 1.9 m) split into lifts of one stop, and none was joined;
41's Floor 1-2 lift doors had no door node, so 4 of 4 stops came to 2 lifts of one.

    add_lifts(g, elements, need, spaces=None) -> [{name, x, y, stops, zs, doors}]; need: the clearance the widest class
    needs; spaces: 01's spaces.json (rooms with footprints, doors with their rooms)
"""

import ast
import math
import re
from importlib import import_module

from shapely.geometry import Polygon

from graph_file import DIGITS

_street = import_module("04_street")
ENTRY_LEVEL, ENTRY_REACH, node_clear = _street.ENTRY_LEVEL, _street.ENTRY_REACH, _street.node_clear

LIFT_DOOR = re.compile(r"elev|lift", re.I)
LIFT_ROOM = re.compile(r"elevator|lift", re.I)
LIFT_REACH = 1.0         # m: lift doors this close in plan, on different storeys, are one lift's stops (no lift room)
SHAFT_OVERLAP = 0.5      # share of the smaller lift room two rooms must overlap by to be one shaft
CAR_INSET = 0.9          # m: the car's centre past the lift door, in the shaft


def _listed(v):
    """A field spaces.json may hold as a list or as its string."""
    return ast.literal_eval(v) if isinstance(v, str) else (v or [])


def shafts_of(spaces):
    """{door id: lift room footprint} for each door that opens into a lift room."""
    if not spaces:
        return {}
    rooms = {r["id"]: r for r in spaces.get("rooms", []) if LIFT_ROOM.search(r.get("name") or "")}
    out = {}
    for d in spaces.get("doors", []):
        lift = next((rooms[i] for i in _listed(d.get("rooms")) if i in rooms), None)
        if lift is not None:
            p = Polygon(_listed(lift["footprint"]))
            if p.is_valid and p.area > 0:
                out[d["id"]] = p
    return out


def lift_links(g, elements, need, spaces=None):
    """Each lift as links of kind "lift" between its stops, appended to g's edges. Returns [{name, x, y, stops, zs,
    doors}]."""
    nodes, edges = g["nodes"], g["edges"]
    clear = node_clear(nodes, edges)
    shaft = shafts_of(spaces)
    doors = sorted((d["z"], d["id"], (d["x"], d["y"], d["z"])) for d in elements
                   if d["cls"] == "lift" or LIFT_DOOR.search(d.get("name") or ""))
    groups = []
    for z, ref, xyz in doors:
        p = shaft.get(ref)
        if p is not None:
            grp = next((q for q in groups if q["shaft"] is not None
                        and q["shaft"].intersection(p).area > SHAFT_OVERLAP * min(p.area, q["shaft"].area)), None)
        else:
            grp = next((q for q in groups if math.hypot(q["x"] - xyz[0], q["y"] - xyz[1]) <= LIFT_REACH), None)
        if grp is None:
            grp = dict(x=xyz[0], y=xyz[1], shaft=p, stops=[], doors=[], zs=set())
            groups.append(grp)
        if any(abs(z - zz) <= ENTRY_LEVEL for zz in grp["zs"]):
            grp["doors"].append(ref)                       # a second door onto the same stop (two faces): one stop
            continue
        near = [(math.hypot(nodes[n][0] - xyz[0], nodes[n][1] - xyz[1]), n) for n in range(len(nodes))
                if nodes[n][6] is not None and nodes[n][4] != "grid" and abs(nodes[n][2] - xyz[2]) <= ENTRY_LEVEL and clear[n] >= need]
        near = [c for c in near if c[0] <= ENTRY_REACH]
        grp["doors"].append(ref)
        if near:
            grp["stops"].append(min(near)[1])
            grp["zs"].add(z)
    lifts = []
    for grp in groups:
        if len(grp["stops"]) < 2:
            continue
        sx = sum(nodes[n][0] for n in grp["stops"]) / len(grp["stops"])
        sy = sum(nodes[n][1] for n in grp["stops"]) / len(grp["stops"])
        if grp["shaft"] is not None:                       # the car in the shaft's middle
            cx, cy = grp["shaft"].centroid.x, grp["shaft"].centroid.y
        else:
            d = math.hypot(grp["x"] - sx, grp["y"] - sy) or 1.0
            cx, cy = grp["x"] + (grp["x"] - sx) / d * CAR_INSET, grp["y"] + (grp["y"] - sy) / d * CAR_INSET
        idx = len(lifts)
        lifts.append(dict(name=f"lift {idx + 1}", x=cx, y=cy, stops=grp["stops"], zs=[nodes[n][2] for n in grp["stops"]],
                          doors=grp["doors"]))
        for i, a in enumerate(grp["stops"]):
            for b in grp["stops"][i + 1:]:
                dz = round(abs(nodes[b][2] - nodes[a][2]), DIGITS)
                edges.append([a, b, dz, "lift", 9.0, dz, None])
    return lifts


def add_lifts(g, elements, need, spaces=None):
    """Step 5: the lifts' links, then the lift field on every link (the lift's index, or None). Returns the lifts."""
    lifts = lift_links(g, elements, need, spaces)
    g["edges"] = [e + [None] for e in g["edges"]]
    for L, lift in enumerate(lifts):
        for e in g["edges"]:
            if e[3] == "lift" and e[0] in lift["stops"] and e[1] in lift["stops"]:
                e[7] = L
    return lifts
