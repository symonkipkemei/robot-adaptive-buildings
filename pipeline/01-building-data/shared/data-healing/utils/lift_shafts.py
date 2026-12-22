"""Which lift shafts the export left as voids, as one gap per stop, ready to be written as a room marked as a lift.

A lift needs no car in the model to be there: its landing doors are (Building D, 2026-11-15: five "Lift Door"s,
one per storey, open onto the stair's well, with no car, no shaft and no room behind them). Step 01 drew each stair room
around the well, so both sides of every lift door are the stair room, and no gap is left for space_gaps to find.

A stop is a passable door named like a lift (02d's pattern), stacked over another at the same place in plan. Its shaft
is the room it stands in, less everything standing in that room up to CLEAR_HEIGHT (flights, landings, stringers,
walls, railings, a modelled car), on either side of the door: the piece with no floor at the stop's level. The landing
in front is floored; the shaft isn't. On Building D, every stop's shaft piece is 0.00 floored and its landing 0.89-1.28 (some
landings overlap the floor slab). A door with different rooms on its two sides already has a shaft room, and is left
alone (Building H), as is a lift whose car is modelled (the car fills the piece) or whose shaft is in no room at all
(Building G: a gap for space_gaps, not this).

    STACK_REACH    0.3 m    lift doors this close in plan, on different storeys, are one lift's stops
    CLEAR_HEIGHT   2.5 m    above a stop's floor: what stands below this is in the room; the shaft is what's left
    BEHIND         0.4 m    either side of the door's middle: a point the shaft, or the landing, covers
    FLOOR_LEVEL    0.15 m   a top surface this close to a stop's floor is floor under the piece
"""

import re

import ifcopenshell.geom
import ifcopenshell.util.element
import ifcopenshell.util.unit
import numpy as np
from shapely.geometry import Point, Polygon
from shapely.ops import unary_union

from utils.space_gaps import (FLOOR_COVER, Gap, SAME_STOREY, TOP_STOREY_HEIGHT, body_on_plan, bodies, ceiling_of, passable,
                              pieces, slab_bodies)

LIFT_NAME = re.compile(r"elev|lift", re.I)
STACK_REACH = 0.3
CLEAR_HEIGHT = 2.5
BEHIND = 0.4
FLOOR_LEVEL = 0.15
STANDING = ("IfcStair", "IfcStairFlight", "IfcSlab", "IfcBeam", "IfcWall", "IfcRailing", "IfcColumn", "IfcTransportElement")


def standing_bodies(f, settings):
    """[(outline from above, lowest z, highest z)] for everything that can fill a stair room, from the geometry
    iterator, as slab_bodies reads slabs (create_shape gives stray vertices on slabs and flights in WSL)."""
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
                found.append((unary_union(triangles).buffer(0), float(v[:, 2].min()), float(v[:, 2].max())))
            if not it.next():
                break
    return found


def across(outline):
    """The unit vector across a door's outline from above: its smallest rotated box's short side."""
    (x0, y0), (x1, y1), (x2, y2) = list(outline.minimum_rotated_rectangle.exterior.coords)[:3]
    a, b = np.array([x1 - x0, y1 - y0]), np.array([x2 - x1, y2 - y1])
    short = a if np.hypot(*a) < np.hypot(*b) else b
    return short / np.hypot(*short)


def stops(f, settings, unit):
    """[[(door, storey, outline, floor z)]], one list per lift, lowest stop first; a lift has two stops or more."""
    doors = []
    for door in f.by_type("IfcDoor"):
        body = body_on_plan(settings, door) if LIFT_NAME.search(door.Name or "") and passable(door, unit) else None
        storey = ifcopenshell.util.element.get_container(door)
        if body and storey is not None:
            doors.append((door, storey, body[0], body[1]))
    lifts = []
    for stop in sorted(doors, key=lambda s: s[3]):
        lift = next((lift for lift in lifts if lift[0][2].centroid.distance(stop[2].centroid) <= STACK_REACH), None)
        if lift is None:
            lifts.append([stop])
        else:
            lift.append(stop)
    return [lift for lift in lifts if len({s[1] for s in lift}) >= 2]


def find(f):
    """[Gap with status "lift"], one per stop of every lift whose shaft is a void inside the room its doors stand in."""
    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    unit = ifcopenshell.util.unit.calculate_unit_scale(f)
    lifts = stops(f, settings, unit)
    if not lifts:
        return []
    rooms = bodies(f, settings, "IfcSpace")
    standing = standing_bodies(f, settings)
    slabs = slab_bodies(f, settings)
    gaps = []
    for lift in lifts:
        shafts = []
        for door, storey, outline, floor in lift:
            middle, normal = outline.centroid, across(outline)
            sides = [Point(middle.x + s * BEHIND * normal[0], middle.y + s * BEHIND * normal[1]) for s in (1, -1)]
            here = [r for r in rooms if abs(r[1] - floor) < SAME_STOREY]
            covering = [[r for r in here if r[0].covers(p)] for p in sides]
            room = min(covering[0], key=lambda r: r[0].area) if covering[0] else None
            if room is None or room is not (min(covering[1], key=lambda r: r[0].area) if covering[1] else None):
                continue
            filled = [o for o, low, high in standing if low < floor + CLEAR_HEIGHT and high > floor + 0.1]
            void = room[0].difference(unary_union(filled).buffer(0.01)) if filled else room[0]
            for side in sides:
                piece = next((p for p in pieces(void) if p.buffer(0.05).covers(side)), None)
                floored = 0.0 if piece is None else sum(o.intersection(piece).area for o, _, top in standing
                                                        if abs(top - floor) < FLOOR_LEVEL) / piece.area
                if piece is not None and floored < FLOOR_COVER:
                    shafts.append((storey, floor, piece))
                    break
        for (storey, floor, piece), above in zip(shafts, shafts[1:] + [None]):
            top = above[1] if above else ceiling_of(piece, slabs, floor, floor + TOP_STOREY_HEIGHT)
            gaps.append(Gap(storey, floor, top, piece, "lift"))
    return gaps
