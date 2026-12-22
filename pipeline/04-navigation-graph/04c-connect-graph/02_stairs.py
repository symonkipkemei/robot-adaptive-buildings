"""04c step 2, stairs: a node per tread and landing, linked up each flight, each flight's ends joined to the medial axis.

One node per stair face (04a's stair surfaces), at the point a robot stands on it (04a works it out: the obstacles are
only known there), with its room (04b's step 1). Two faces of one flight are linked where they meet along at least
STAIR_SHARED of edge and are no more than one riser apart: kind "stair", its rise the height difference, its clearance
half the shared edge (the flight's clear width). Each flight's foot and top is joined to the widest medial-axis node
within STAIR_REACH of it on a level within one riser, never to a grid point; where two levels qualify, the one the
face meets along at least STAIR_SHARED of edge, then the one nearest in height.

    add_stairs(g, faces, levels, room_at) -> (stair links, ends joined); faces [{z, storey, kind, group, poly, at}]
"""

import math
import sys
from importlib import import_module
from pathlib import Path

from shapely.geometry import Point

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "04a-build-graph"))   # 04a's step 1: the stair limits
_model = import_module("01_model")
STAIR_RISE, STAIR_TOUCH = _model.STAIR_RISE, _model.STAIR_TOUCH
shared_edges = import_module("01_steps").shared_edges

STAIR_SHARED = 0.2       # m: two stair faces meet along at least this much edge (less is a corner touching)
STAIR_REACH = 0.75       # m: a flight's foot or top is joined to a medial-axis node this close in plan


def add_stairs(g, faces, levels, room_at):
    """Step 2: a node per tread and landing, linked up each flight, each flight's foot and top joined to a medial-axis
    node of levels (with "z", "ids" and "polys"). Appends to g; returns (stair links, ends joined)."""
    for s in faces:
        s["id"] = g.node(s["at"][0], s["at"][1], s["z"], s["storey"], s["kind"], s["group"], None, None)
        n = g.nodes[s["id"]]
        n[6] = room_at(n[0], n[1], n[2])
    widest = {}                                                 # per floor node, the clearance of its widest link
    for a, b, _, kind, c, _ in g.edges:
        if kind == "floor":
            widest[a] = max(widest.get(a, 0.0), c)
            widest[b] = max(widest.get(b, 0.0), c)
    flights = 0
    for i, A in enumerate(faces):
        for B in faces[i + 1:]:
            if A["group"] != B["group"] or abs(A["z"] - B["z"]) > STAIR_RISE or A["poly"].distance(B["poly"]) > STAIR_TOUCH:
                continue
            meets = [m for m in shared_edges(A["poly"], B["poly"], STAIR_TOUCH / 2) if m[1] >= STAIR_SHARED]
            if meets:
                g.edge(A["id"], B["id"], "stair", max(w for _, w in meets) / 2, A["z"] - B["z"])
                flights += 1
    ends = 0
    floor_levels = [(L["z"], L["ids"], L["polys"]) for L in levels]
    for grp in sorted({f["group"] for f in faces}):
        mine = [f for f in faces if f["group"] == grp]
        for end, sign in ((min(mine, key=lambda f: f["z"]), -1), (max(mine, key=lambda f: f["z"]), 1)):
            best = None
            for z, ids, polys in floor_levels:
                rise = sign * (z - end["z"])
                if not ids or not (-0.01 <= rise <= STAIR_RISE):
                    continue
                if min(p.distance(end["poly"]) for p in polys) > STAIR_REACH:
                    continue
                # The widest floor node within reach of the end face (the medial line in front of the
                # stair), not merely the nearest: the nearest can sit by a wall with no link a body fits.
                near = [n for n in ids if end["poly"].distance(Point(g.nodes[n][:2])) <= STAIR_REACH]
                if not near:
                    continue
                n = max(near, key=lambda k: (round(widest.get(k, 0.0), 2), -end["poly"].distance(Point(g.nodes[k][:2]))))
                meets = [w for p in polys for _, w in shared_edges(p, end["poly"], STAIR_TOUCH)]
                # The level the end face meets along an edge wins, then the one nearest in height, then the widest
                # node: by widest node alone the top of Building A's #502 went to R183's floor (0.44 m), which it
                # touches at a corner (0.09 m), not to the landing it climbs onto (0.37 m, 0.08 m lower).
                score = (bool(meets) and max(meets) >= STAIR_SHARED, -round(abs(z - end["z"]), 3), widest.get(n, 0.0))
                if best is None or score > best[0]:
                    best = (score, n, abs(z - end["z"]), max(meets) / 2 if meets else None)
            if best is None:
                continue
            _, n, rise, width = best
            r = end["poly"].minimum_rotated_rectangle
            xy = list(r.exterior.coords)[:4]
            long_side = max(math.dist(xy[k], xy[k + 1]) for k in range(3))
            g.edge(end["id"], n, "stair", width if width else long_side / 2, rise)
            ends += 1
    return flights, ends
