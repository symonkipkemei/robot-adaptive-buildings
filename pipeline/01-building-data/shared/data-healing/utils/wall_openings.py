"""Which holes in walls are passages the model left without a door.

Revit's wall openings are holes and nothing else: no door, no frame. A step that only knows a passage through its
door reads one as solid wall, and the rooms either side as sealed (Building A's R65, 2026-11-14). A hole is a passage
when it is in a wall (thin across, seen from above), nothing fills it, it isn't one layer of a filled hole, and its
foot is at a floor beside it. Low holes count too: the door 04 gives one is only as tall as the hole, so later steps
see a passage the model says no one can walk through, instead of nothing.

A hole through a layered wall is one IfcOpeningElement per layer, and a door fills only its host's; the empty layers
around it are not passages. Nor is the hole a curtain wall cuts in the wall it sits in: Revit leaves it empty, but the
curtain wall stands in it, and its door panel is the way through (space_gaps.curtain_walls). Building A's storefronts
(2026-11-14) first gave seven such holes a door.

A hole must also go through: a recess cut in one layer of a layered wall, with the wall behind it solid, is not a
passage (Building A's stair wall on Levels 2 and 4, 2026-11-14). A line straight across the wall, through the hole at
three heights inside it, must meet no wall: the walls' meshes already have their doors' and windows' holes cut (01's
tessellation), so a real opening lets it through and a recess stops it. Bodies come from the geometry iterator (create_shape is unreliable in WSL).
"""

from dataclasses import dataclass, field

import ifcopenshell.geom
import numpy as np
from shapely import MultiPoint
from shapely.geometry import Point

WALL_THICKEST = 0.8      # m: a hole thinner than this across is in a wall (Building A's thickest is 29" = 0.74 m)
SAME_HOLE = 0.3          # m: holes this close, overlapping in height, are one hole through several layers
AT_FLOOR = 0.5           # m: a hole's foot within this of a slab's top beside it stands on that floor
FLOOR_BESIDE = 0.6       # m: how far from the hole that slab may be, seen from above
THROUGH_REACH = 0.5      # m: the line across a hole runs this far beyond it on each side
THROUGH_AT = (0.25, 0.5, 0.75)   # where up the hole the lines across it run, as a share of its height


@dataclass
class Opening:
    elements: list               # the IfcOpeningElements: the hole, one per wall layer
    x: float
    y: float
    z0: float                    # its foot
    z1: float                    # its head
    width: float
    layers: list = field(default_factory=list)


def bodies(f, elements):
    """{step id: world vertices} from the geometry iterator."""
    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    out = {}
    it = ifcopenshell.geom.iterator(settings, f, 1, include=elements) if elements else None
    if it is not None and it.initialize():
        while True:
            shape = it.get()
            v = np.array(shape.geometry.verts).reshape(-1, 3)
            if len(v) and np.isfinite(v).all():
                out[shape.id] = v
            if not it.next():
                break
    return out


def wall_meshes(f):
    """[(bounds min, bounds max, triangles (n, 3, 3))] for every wall and column, from the geometry iterator."""
    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    walls = f.by_type("IfcWall") + f.by_type("IfcColumn")
    out = []
    it = ifcopenshell.geom.iterator(settings, f, 1, include=walls) if walls else None
    if it is not None and it.initialize():
        while True:
            g = it.get().geometry
            v = np.array(g.verts).reshape(-1, 3)
            t = np.array(g.faces).reshape(-1, 3)
            if len(t) and np.isfinite(v).all():
                out.append((v.min(axis=0), v.max(axis=0), v[t]))
            if not it.next():
                break
    return out


def blocked(a, b, meshes):
    """Whether the segment a-b meets any of the meshes (Moller-Trumbore, on the triangles near it)."""
    lo, hi = np.minimum(a, b) - 0.01, np.maximum(a, b) + 0.01
    d = b - a
    for mn, mx, tri in meshes:
        if (mx < lo).any() or (mn > hi).any():
            continue
        e1, e2 = tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]
        p = np.cross(d, e2)
        det = (e1 * p).sum(axis=1)
        ok = np.abs(det) > 1e-12
        inv = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0)
        s = a - tri[:, 0]
        u = (s * p).sum(axis=1) * inv
        q = np.cross(s, e1)
        w = (q * d).sum(axis=1) * inv
        t = (q * e2).sum(axis=1) * inv
        if (ok & (u >= 0) & (w >= 0) & (u + w <= 1) & (t >= 0) & (t <= 1)).any():
            return True
    return False


def goes_through(hole, across_dir, thickness, meshes):
    """Whether lines straight across the wall, through the hole at THROUGH_AT of its height, all meet no wall."""
    reach = thickness / 2 + THROUGH_REACH
    for share in THROUGH_AT:
        z = hole.z0 + share * (hole.z1 - hole.z0)
        centre = np.array([hole.x, hole.y, z])
        step = np.array([across_dir[0], across_dir[1], 0.0]) * reach
        if blocked(centre - step, centre + step, meshes):
            return False
    return True


def outline(v):
    """(centre, thickness across, length along) of a body seen from above, or None."""
    rect = MultiPoint(v[:, :2]).minimum_rotated_rectangle
    if rect.geom_type != "Polygon":
        return None
    c = list(rect.exterior.coords)
    sides = sorted([Point(c[0]).distance(Point(c[1])), Point(c[1]).distance(Point(c[2]))])
    return rect.centroid, sides[0], sides[1], across_of(c)


def across_of(c):
    """The unit direction across a rectangle's short side (straight through the wall)."""
    a, b, d = np.array(c[0]), np.array(c[1]), np.array(c[3])
    short = b - a if np.linalg.norm(b - a) < np.linalg.norm(d - a) else d - a
    n = np.linalg.norm(short)
    return short / n if n else np.array([1.0, 0.0])


def find(f, slabs, curtains=()):
    """Every hole that is a passage with no door. slabs: [(outline, bottom, top)] (space_gaps.slab_bodies); curtains:
    [(outline, lowest z, highest z)] (space_gaps.curtain_walls)."""
    holes = f.by_type("IfcOpeningElement")
    v = bodies(f, holes)
    filled, empty = [], []
    for o in holes:
        if o.id() not in v or (shape := outline(v[o.id()])) is None:
            continue
        centre, across, along, direction = shape
        entry = (o, centre, float(v[o.id()][:, 2].min()), float(v[o.id()][:, 2].max()), across, along, direction)
        (filled if o.HasFillings else empty).append(entry)

    overlaps = lambda a, b: a[2] < b[3] and b[2] < a[3] and a[1].distance(b[1]) < SAME_HOLE
    found = []
    for e in sorted(empty, key=lambda e: e[0].id()):
        o, centre, z0, z1, across, along, direction = e
        if across > WALL_THICKEST or any(overlaps(e, k) for k in filled):
            continue                   # a hole in a floor, or one layer of a door's or window's hole
        if any(line.distance(centre) < SAME_HOLE and z0 < high and low < z1 for line, low, high in curtains):
            continue                   # the hole a curtain wall cuts in its host wall
        same = next((h for h in found if h.z0 < z1 and z0 < h.z1 and Point(h.x, h.y).distance(centre) < SAME_HOLE), None)
        if same:
            same.elements.append(o)
            same.layers.append((direction, across))
            continue
        found.append(Opening([o], centre.x, centre.y, z0, z1, along, layers=[(direction, across)]))
    at_floor = [h for h in found if any(abs(top - h.z0) < AT_FLOOR and footprint.distance(Point(h.x, h.y)) < FLOOR_BESIDE
                                        for footprint, _, top in slabs)]
    meshes = wall_meshes(f) if at_floor else []
    return [h for h in at_floor if goes_through(h, h.layers[0][0], max(t for _, t in h.layers), meshes)]
