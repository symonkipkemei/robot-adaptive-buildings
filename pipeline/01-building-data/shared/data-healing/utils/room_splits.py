"""Which rooms the export drew over several rooms, and the rooms its partitions divide each into.

Building E's attic (user, 2026-11-16) is one 161 m² IfcSpace, but timber partitions divide it into rooms off a
corridor, each with a door. space_gaps can't see them: a room covers the whole floor, so no gap is left.

A room splits when the upright elements standing in it at CUT_HEIGHT above its floor, joined over JOIN, divide its
footprint into two or more pieces of MIN_PIECE or more that a passable door reaches. Upright means walls, columns,
doors, and beams or members taller than UPRIGHT_HEIGHT and under UPRIGHT_PLAN in plan: the attic's studs are
IfcBeams ("M_Dimension Lumber"), and its sloped rafters, also IfcBeams, cross the cut. Taking every beam cut each
attic room in two (16 pieces); taking only upright ones, joined over 0.35 m, gives 7 rooms of 9.5-14.4 m² and a 62 m²
corridor (8 pieces); with no joining the studs leave gaps and nothing splits. A room with a piece no door reaches keeps
that piece out (a shaft, or the space behind a cupboard), and a room with only one reached piece isn't split at all,
so a free-standing post or a cupboard never splits a room.

    CUT_HEIGHT       1.2 m    space_gaps' cut: through door openings, below most window heads
    JOIN             0.35 m   studs this far apart are one partition
    UPRIGHT_HEIGHT   1.5 m    a beam or member at least this tall stands upright
    UPRIGHT_PLAN     0.06 m²  and is at most this big in plan (a 100 x 150 stud is 0.015 m²)
    MIN_PIECE        0.3 m²   space_gaps' smallest gap
"""

from dataclasses import dataclass

import ifcopenshell.geom
import ifcopenshell.util.element
import ifcopenshell.util.unit
import numpy as np
from shapely.geometry import Polygon
from shapely.ops import unary_union

from utils.space_gaps import (CUT_HEIGHT, DOOR_REACH, MIN_GAP_AREA, SAME_STOREY, body_on_plan, door_positions, passable,
                              pieces)

JOIN = 0.35
UPRIGHT_HEIGHT = 1.5
UPRIGHT_PLAN = 0.06
MIN_PIECE = MIN_GAP_AREA
STANDING = ("IfcWall", "IfcColumn", "IfcDoor", "IfcBeam", "IfcMember")


@dataclass
class Split:
    space: object        # the IfcSpace drawn over several rooms
    storey: object       # its IfcBuildingStorey
    z0: float            # its floor
    z1: float            # its ceiling
    pieces: list         # [Polygon], one per room a door reaches
    left: float          # m², the pieces no door reaches


def standing(f, settings):
    """[(outline from above, lowest z, highest z)] for every upright element, from the geometry iterator."""
    found = []
    elements = [e for cls in STANDING for e in f.by_type(cls)]
    it = ifcopenshell.geom.iterator(settings, f, 1, include=elements) if elements else None
    if it is not None and it.initialize():
        while True:
            shape = it.get()
            v = np.array(shape.geometry.verts).reshape(-1, 3)
            faces = np.array(shape.geometry.faces).reshape(-1, 3)
            triangles = [t for t in (Polygon(v[k][:, :2]) for k in faces) if t.is_valid and t.area > 1e-6]
            if triangles and np.isfinite(v).all():
                outline, low, high = unary_union(triangles).buffer(0), float(v[:, 2].min()), float(v[:, 2].max())
                timber = f.by_id(shape.id).is_a("IfcBeam") or f.by_id(shape.id).is_a("IfcMember")
                if not timber or (high - low >= UPRIGHT_HEIGHT and outline.area <= UPRIGHT_PLAN):
                    found.append((outline, low, high))
            if not it.next():
                break
    return found


def find(f):
    """[Split], one per IfcSpace its upright elements divide into two or more rooms a passable door reaches."""
    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    unit = ifcopenshell.util.unit.calculate_unit_scale(f)
    uprights = standing(f, settings)
    doors = [at for door, at in zip(f.by_type("IfcDoor"), door_positions(f, settings, unit)) if passable(door, unit)]
    splits = []
    for space in f.by_type("IfcSpace"):
        body = body_on_plan(settings, space)
        if not body:
            continue
        outline, low, high = body
        cut = low + CUT_HEIGHT
        here = [o for o, lo, hi in uprights if lo <= cut <= hi and o.intersects(outline)]
        if not here:
            continue
        solid = unary_union(here).buffer(JOIN).buffer(-JOIN)
        parts = [p for p in pieces(outline.difference(solid.buffer(0.01))) if p.geom_type == "Polygon" and p.area >= MIN_PIECE]
        reached = [p for p in parts if any(p.distance(point) <= DOOR_REACH and abs(z - low) < SAME_STOREY for point, z in doors)]
        if len(reached) >= 2:
            storey = ifcopenshell.util.element.get_aggregate(space) or ifcopenshell.util.element.get_container(space)
            splits.append(Split(space, storey, low, high, reached, sum(p.area for p in parts if p not in reached)))
    return splits
