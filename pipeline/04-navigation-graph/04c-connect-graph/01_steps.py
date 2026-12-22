"""04c step 1, steps: split levels on one storey joined where they meet, on the medial axis only.

Where two levels meet (within LEVEL_GAP in plan) and differ by no more than STEP_MAX in height, a link of kind "step"
across each edge they share, between the nearest medial-axis node of each: its rise the height difference, its
clearance half the shared edge. More than STEP_MAX apart is a storey, joined by stairs (step 2) or a lift (step 5).

    add_steps(g, levels) -> the number of step links; levels [{z, ids: medial-axis node ids, polys: scope pieces}]
    nearest(g, ids, x, y), shared_edges(a, b, gap): also used by step 2
"""

import math

import numpy as np
import shapely

LEVEL_GAP = 0.05         # m: two levels this close in plan meet
STEP_MAX = 0.5           # m: and are joined by a step if no further apart in height (more is a storey)


def nearest(g, ids, x, y):
    """The node of ids nearest (x, y) in plan, with its distance."""
    arr = np.array([g.nodes[i][:2] for i in ids])
    k = int(np.argmin(((arr - (x, y)) ** 2).sum(1)))
    return ids[k], float(math.dist(arr[k], (x, y)))


def shared_edges(a, b, gap):
    """The pieces of boundary where polygons a and b meet (within gap): [(midpoint, length)]."""
    meet = a.buffer(gap).intersection(b.buffer(gap))
    out = []
    for piece in shapely.get_parts(meet):
        if piece.is_empty or piece.area <= 0:
            continue
        r = piece.minimum_rotated_rectangle
        xy = list(r.exterior.coords)[:4]
        sides = sorted(math.dist(xy[i], xy[i + 1]) for i in range(3))
        c = piece.centroid
        out.append(((c.x, c.y), sides[-1]))
    return out


def add_steps(g, levels):
    """Step 1: where two levels meet in plan and differ by no more than STEP_MAX in height, a link across each shared
    edge, between the nearest of each level's medial-axis nodes. Appends to g's links; returns the count."""
    steps = 0
    for i, A in enumerate(levels):
        for B in levels[i + 1:]:
            if abs(A["z"] - B["z"]) > STEP_MAX or not A["ids"] or not B["ids"]:
                continue
            for pa in A["polys"]:
                for pb in B["polys"]:
                    if pa.distance(pb) > LEVEL_GAP:
                        continue
                    for (x, y), width in shared_edges(pa, pb, LEVEL_GAP):
                        a, _ = nearest(g, A["ids"], x, y)
                        b, _ = nearest(g, B["ids"], x, y)
                        g.edge(a, b, "step", width / 2, A["z"] - B["z"])
                        steps += 1
    return steps
