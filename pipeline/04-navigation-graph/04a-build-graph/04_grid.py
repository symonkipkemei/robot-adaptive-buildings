"""04a step 4, grid: each space's own grid beside the medial axis, every point with its clearance. No robot sizes.

Each room of the scope is mapped edge to edge in its own direction at its own spacing: its width, read from the medial
axis inside it (corner spurs left out, then the WIDTH_PERCENTILE), divided by K_ROWS, kept within
SPACING_MIN-SPACING_MAX. Rows are centred, so the outer ones are at most half a spacing from a wall. A door box gets
no grid: a doorway holds only the medial axis, so the door node is the one way through a door and only medial links
pass one (user, 2026-12-06; until then the box carried on its room's rows, and the grid links in it had to carry the
door's label so a shut door closed them too). Every point keeps its clearance (its distance to the walls); nothing is
dropped: which points a class may use is 04c's. Grid links join neighbours (up to a diagonal apart) in one room only:
each room has its own grid, and a robot changes room on the medial axis (user, 2026-12-06).

    grid(area, walls, rooms, nodes, links, axis_ids, k_rows) -> (first grid node id, per-point spacing,
    per-space sizes); appends nodes [x, y, "grid", clearance] and links [a, b, length, "grid", clearance]
"""

import math

import numpy as np
import shapely
from shapely import affinity
from shapely.geometry import Point

from importlib import import_module

_scope = import_module("02_scope")                       # step 2: the files are numbered, so imported by name
ROOM_GROW, room_shape = _scope.ROOM_GROW, _scope.room_shape

BODY_SHARE = 0.5         # axis nodes narrower than this share of a space's median width are corner spurs
WIDTH_PERCENTILE = 25    # a space's width for spacing: this percentile of its axis width, spurs left out
K_ROWS = 8               # rows across a space: its spacing = its width from the medial axis / K_ROWS (local feature size, as
                         # in graded mesh generation). Tried 4 and 16 and a fixed 0.25 m (2026-12-06): the route
                         # report doesn't change, it is read from the geometry
SPACING_MIN, SPACING_MAX = 0.0625, 0.5   # m: the spacing is kept within these


def building_angle(shape):
    """The direction of the longest side of the shape's smallest enclosing rectangle, in degrees."""
    xy = list(shape.minimum_rotated_rectangle.exterior.coords)
    a, b = max(zip(xy[:-1], xy[1:]), key=lambda p: math.dist(*p))
    return math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))


def mapped_cells(pieces, walls, steps):
    """Grid points mapping each piece (a room's floor) edge to edge: (points, clearances, spacings, lattice).

    Turn the piece square to its own longest side, then across its width w put n = ceil(w / s) rows centred, so the
    outer rows are at most half a spacing from the walls; the same along its length. Points strictly inside the piece
    are kept, whatever their clearance (mapping, not deciding); duplicates where pieces meet are dropped. lattice: per
    point, the piece it is on, so grid links stay within one room.
    """
    def rows(a, b, s):
        n = max(1, math.ceil((b - a) / s - 1e-9))
        m = ((b - a) - (n - 1) * s) / 2
        return a + m + s * np.arange(n)
    found, spacing, lattice = [], [], []
    for i, piece in enumerate(pieces):
        if piece.is_empty or piece.area < 1e-4:
            continue
        angle, c = building_angle(piece), piece.centroid
        turned = affinity.rotate(piece, -angle, origin=c)
        x0, y0, x1, y1 = turned.bounds
        gx, gy = np.meshgrid(rows(x0, x1, steps[i]), rows(y0, y1, steps[i]))
        pts = shapely.points(np.c_[gx.ravel(), gy.ravel()])
        pts = pts[shapely.contains(turned, pts)]
        found += [affinity.rotate(p, angle, origin=c) for p in pts]
        spacing += [steps[i]] * len(pts)
        lattice += [i] * len(pts)
    kept, kept_s, kept_l = [], [], []
    if found:
        tree = shapely.STRtree(found)
        gone = set()
        for k, p in enumerate(found):                         # first come, first kept; drop others within a third of a step
            if k in gone:
                continue
            kept.append(p); kept_s.append(spacing[k]); kept_l.append(lattice[k])
            gone.update(int(m) for m in tree.query(p.buffer(spacing[k] / 3)) if m != k)
    pts = np.array(kept, dtype=object)
    return pts, (shapely.distance(pts, walls) if len(pts) else np.array([])), np.array(kept_s), np.array(kept_l)


def space_width(piece, nodes, axis_ids):
    """A space's width, read from the medial axis: the narrow end of the free width (2 x clearance) along it.

    Not the least: the axis's spurs run into every corner, where width falls to nothing. Axis nodes narrower than
    BODY_SHARE of the median are taken as spurs and dropped; the WIDTH_PERCENTILE of the rest is the width, so the
    narrower parts of a space get enough rows and its wider parts a few more than they need. A space with no axis node
    inside (a sliver) falls back to twice its area over its perimeter, the width of a long thin strip.
    """
    inside = np.array([2 * nodes[i][3] for i in axis_ids if piece.covers(Point(nodes[i][0], nodes[i][1]))])
    if not len(inside):
        return 4 * piece.area / max(piece.length, 1e-9)
    body = inside[inside >= BODY_SHARE * np.median(inside)]       # drop the spurs into corners
    return float(np.percentile(body, WIDTH_PERCENTILE))


def width_spread(piece, nodes, axis_ids):
    """The 10th, 50th and 90th percentile of free width (2 x clearance) along the axis inside a space, or None."""
    inside = [2 * nodes[i][3] for i in axis_ids if piece.covers(Point(nodes[i][0], nodes[i][1]))]
    return [round(float(v), 3) for v in np.percentile(inside, [10, 50, 90])] if inside else None


def space_step(piece, nodes, axis_ids, k_rows):
    """Grid spacing for a space: its width over k_rows, kept within SPACING_MIN and SPACING_MAX (no robot sizes)."""
    return min(SPACING_MAX, max(SPACING_MIN, space_width(piece, nodes, axis_ids) / k_rows))


def grid(area, walls, rooms_here, nodes, links, axis_ids, k_rows):
    """Step 4 on one level, the grid: each room mapped at its own spacing (its width from the medial axis / k_rows),
    door boxes left to the medial axis; every point kept with its clearance, no robot sizes. Grid links join neighbours
    in the same room only: a robot moves from one room to the next on the medial axis, through the door node (user,
    2026-12-06). Appends nodes and links; returns (first grid node id,
    per-point spacing, per-space sizes)."""
    first = len(nodes)
    if area.is_empty:
        return first, np.array([]), []
    rooms = [room_shape(r).buffer(ROOM_GROW).intersection(area) for r in rooms_here]   # each mapped to its own walls
    pieces = [q for p in rooms for q in shapely.get_parts(p) if q.area >= 1e-4]         # door boxes: no grid
    steps = [space_step(q, nodes, axis_ids, k_rows) for q in pieces]
    pts, clear, spacing, lattice = mapped_cells(pieces, walls, steps)
    sizes = [dict(width=round(space_width(q, nodes, axis_ids), 3), step=round(s, 4), area=round(q.area, 2),
                  spread=width_spread(q, nodes, axis_ids)) for q, s in zip(pieces, steps)]
    coords = np.array([[p.x, p.y] for p in pts]) if len(pts) else np.zeros((0, 2))
    for (x, y), c in zip(coords, clear):
        nodes.append([float(x), float(y), "grid", float(c)])
    if not len(coords):
        return first, spacing, sizes
    tree = shapely.STRtree(shapely.points(coords))
    pairs = [(k, int(m)) for k, (x, y) in enumerate(coords) for m in tree.query(Point(x, y).buffer(spacing[k] * 1.5))
             if m > k and lattice[m] == lattice[k] and math.dist(coords[k], coords[m]) <= 1.5 * spacing[k] + 1e-9]
    if pairs:
        segs = shapely.linestrings([[coords[k], coords[m]] for k, m in pairs])
        inside = shapely.covers(area, segs)
        mid_c = shapely.distance(shapely.points([(coords[k] + coords[m]) / 2 for k, m in pairs]), walls)
        # A grid link is at most 1.5 spacings long: its least clearance is taken from its two ends and its middle,
        # measured in one batch (sampling every 0.02 m, as for axis links, is too slow on fine grids).
        for (k, m), ok, cm in zip(pairs, inside, mid_c):
            if ok:
                links.append([first + k, first + m, float(math.dist(coords[k], coords[m])), "grid", float(min(clear[k], clear[m], cm))])
    return first, spacing, sizes
