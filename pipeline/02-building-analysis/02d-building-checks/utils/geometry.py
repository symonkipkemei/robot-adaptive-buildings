"""Plan geometry the checks share: footprints, door normals, clear depths, clear widths, turning circles.

Small copies of 02a's mesh reader and door normal live here on purpose: a step imports no other step's
code (pipeline README).
"""

import math

import numpy as np
from shapely import MultiPoint
from shapely.errors import GEOSException
from shapely.geometry import Point, Polygon, box
from shapely.affinity import rotate, translate
from shapely.ops import unary_union

UP = 0.7            # a triangle whose normal has z above this faces up (a floor, a tread)
DOWN = -0.7         # and below this faces down (a soffit, an underside)


def meshes(f, elements):
    """{step id: (vertices (n, 3), faces (m, 3))} in world coordinates, for the elements that mesh.

    ifcopenshell.geom.iterator, not create_shape: with IfcOpenShell 0.8.3 in WSL, create_shape returned
    garbage vertices (~1e-310) on slabs and stair flights and two reads disagreed (see 02a, 2026-11-13).
    """
    import ifcopenshell.geom
    if not elements:
        return {}
    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    out = {}
    it = ifcopenshell.geom.iterator(settings, f, 1, include=list(elements))
    if it.initialize():
        while True:
            shape = it.get()
            v = np.array(shape.geometry.verts).reshape(-1, 3)
            faces = np.array(shape.geometry.faces).reshape(-1, 3)
            if np.isfinite(v).all() and len(v) >= 3:
                out[shape.id] = (v, faces)
            if not it.next():
                break
    return out


def hull(v):
    return MultiPoint(v[:, :2]).convex_hull


def triangles(v, faces, facing=None):
    """Plan triangles of a mesh, as (polygon, centroid z), optionally only those facing up or down."""
    out = []
    for a, b, c in faces:
        p = v[[a, b, c]]
        n = np.cross(p[1] - p[0], p[2] - p[0])
        length = np.linalg.norm(n)
        if length < 1e-9:
            continue
        nz = n[2] / length
        if facing == "up" and nz < UP or facing == "down" and nz > DOWN:
            continue
        t = Polygon(p[:, :2])
        if t.area > 1e-6:
            out.append((t, float(p[:, 2].mean())))
    return out


def footprint(v, faces):
    """The exact plan of a mesh's upward faces (a slab's top, with its holes); its hull when none face up."""
    tops = [t for t, _ in triangles(v, faces, "up")]
    return unary_union(tops).buffer(0.001).buffer(-0.001) if tops else hull(v)


def plan_normal(v):
    """Unit normal (x, y) across a door body's smallest rotated box, or None when the body gives none."""
    try:
        rect = MultiPoint(v[:, :2]).minimum_rotated_rectangle
        (x0, y0), (x1, y1), (x2, y2) = list(rect.exterior.coords)[:3]
    except (GEOSException, ValueError, AttributeError):
        return None
    a, b = (x1 - x0, y1 - y0), (x2 - x1, y2 - y1)
    long = a if math.hypot(*a) >= math.hypot(*b) else b
    length = math.hypot(*long)
    return (-long[1] / length, long[0] / length) if length > 0 else None


def rect_sides(shape):
    """(long, short) sides of a shape's smallest rotated rectangle."""
    rect = shape.minimum_rotated_rectangle
    if rect.geom_type != "Polygon":
        return 0.0, 0.0
    (x0, y0), (x1, y1), (x2, y2) = list(rect.exterior.coords)[:3]
    a, b = math.hypot(x1 - x0, y1 - y0), math.hypot(x2 - x1, y2 - y1)
    return max(a, b), min(a, b)


def strip(centre, normal, sign, width, depth, start=0.15):
    """A rectangle `width` wide reaching `depth` from a door's face, on side `sign` (+1 or -1) of its normal."""
    nx, ny = normal
    r = box(-width / 2, start, width / 2, start + depth)
    r = rotate(r, math.degrees(math.atan2(ny * sign, nx * sign)) - 90, origin=(0, 0))
    return translate(r, centre[0], centre[1])


FACE_MIN = 0.15   # m from the door's centre line: past the leaf and lining
FACE_MAX = 0.8    # m: the thickest wall a door stands in, plus its finishes (Building A's is 29" = 0.74 m)


def face(free, centre, normal, sign, step=0.01):
    """How far out from the door's centre line the room's floor begins, on side `sign`: at least FACE_MIN.

    The wall can be thicker on one side than FACE_MIN: Building A's corridor floors begin 0.29-0.44 m out
    (2026-11-15), and a strip starting at 0.15 m stood in the wall, so every corridor side measured 0.0 m."""
    nx, ny = normal
    t = FACE_MIN
    while t <= FACE_MAX:
        if free.covers(Point(centre[0] + sign * t * nx, centre[1] + sign * t * ny)):
            return t
        t += step
    return FACE_MIN


def clear_depth(free, centre, normal, sign, width, limit=3.0, step=0.05):
    """How far a `width`-wide strip reaches into `free` before leaving it (m, up to limit), from where the room's
    floor begins in front of the door (face)."""
    if free is None or free.is_empty:
        return 0.0
    grown = free.buffer(0.02)
    start = face(grown, centre, normal, sign)
    depth = 0.0
    while depth + step <= limit and grown.covers(strip(centre, normal, sign, width, depth + step, start)):
        depth += step
    return round(depth, 2)


STILL = ("sliding", "folding", "opening", "rolling", "revolving")     # 02a's kinds with no leaf swinging into a side


def swing(door, normal, sign):
    """The swing a door adds on side `sign` of `normal` (m): one leaf's width, the door's OverallWidth over its
    leaves (a double door's are half each), where one of 02a's leaf vectors points into that side. 02a gives the
    direction and the count, not the length: its leaf is the body's extent, frame included (Building C's entrance
    doors: 1.041 m against an OverallWidth of 0.914). 0 where no leaf opens into it, or the door doesn't swing
    (sliding, folding, a doorway, rolling, revolving); the door's overall width, on every side, where 02a records no
    swing (no OperationType: the strict option). 02d's normal and 02a's may point opposite ways; the dot product
    with sign × normal doesn't care."""
    o = (door.get("info") or {}).get("orientation") or {}
    if o.get("kind") in STILL:
        return 0.0
    if o.get("kind") != "swing" or not normal:
        return door["overall"]
    leaves = o["vectors"]
    into = any(v["dir"][0] * sign * normal[0] + v["dir"][1] * sign * normal[1] > 0 for v in leaves)
    return door["overall"] / len(leaves) if into and leaves else 0.0


def strict(door):
    """Whether 02d adds this door's swing on every side: 02a records no way it opens."""
    kind = ((door.get("info") or {}).get("orientation") or {}).get("kind")
    return kind != "swing" and kind not in STILL


def side_point(centre, normal, sign, distance=0.7):
    return Point(centre[0] + sign * distance * normal[0], centre[1] + sign * distance * normal[1])


def turning_diameter(free, point, reach=1.2, grid=0.1):
    """The largest clear circle centred within `reach` of `point` inside `free` (m, its diameter)."""
    if free is None or free.is_empty:
        return 0.0
    area = free.intersection(point.buffer(reach))
    if area.is_empty:
        return 0.0
    boundary = free.boundary
    x0, y0, x1, y1 = area.bounds
    best = 0.0
    for x in np.arange(x0, x1 + grid, grid):
        for y in np.arange(y0, y1 + grid, grid):
            p = Point(x, y)
            if area.covers(p):
                best = max(best, boundary.distance(p))
    return round(2 * best, 2)


def clear_width(shape, keep=0.9, precision=0.01):
    """The width most of a space offers: 2 x the largest d at which eroding by d leaves one piece, and opening
    by d (erode, then grow back) keeps at least `keep` of its area. A pinch that cuts the space in two, or a
    narrow stretch that holds a tenth of it, sets the width. A short pinch (a pillar) is missed: that is
    a route question, answered on the graph (step 11's "passage too tight").
    """
    if shape is None or shape.is_empty or shape.area == 0:
        return 0.0

    def holds(d):
        eroded = shape.buffer(-d, join_style="mitre")
        if eroded.is_empty or len(getattr(eroded, "geoms", [eroded])) > 1:
            return False
        return eroded.buffer(d, join_style="mitre").area >= keep * shape.area

    lo, hi = 0.0, max(rect_sides(shape)) / 2
    while hi - lo > precision / 2:
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if holds(mid) else (lo, mid)
    return round(2 * lo, 2)
