"""Which enclosed places in an IFC have no room, and whether each should get one.

The walls, columns, doors and windows standing at CUT_HEIGHT above a storey, seen from above, leave holes:
the places they enclose. Whatever part of a hole no IfcSpace covers is a gap. On Building C this holds up:
all 81 of its rooms fall inside a hole.

A gap is "recoverable" if a door someone can walk through reaches it, since a robot can be sent there. One with
no such door is a shaft or chase, and one on a stair is circulation that 09 labels differently, so those are
reported and left alone. A room added for a shaft would count as a room no robot can reach. A hatch doesn't count:
Building A's R199 (2026-11-15) was recovered behind a 0.69 m hole at the foot of a wall, and joined a flat through it.
"""

from dataclasses import dataclass

import ifcopenshell.geom
import numpy as np
import ifcopenshell.util.placement
import ifcopenshell.util.shape
import ifcopenshell.util.element
import ifcopenshell.util.unit
from shapely.geometry import MultiPolygon, Point, Polygon
from shapely.ops import unary_union

CUT_HEIGHT = 1.2         # m above the storey: through door openings, below most window heads
MIN_GAP_AREA = 0.3       # m2: Building C's smallest modelled room is 0.4
EDGE_STRIP = 0.1         # m: gaps thinner than twice this are the strip between a room outline and its wall
ROOM_MARGIN = 0.05       # m: room outlines stop just short of walls, and this keeps that from reading as a gap
DOOR_REACH = 0.3         # m: the same reach 05 uses to join a door to a room
STAIR_OVERLAP = 0.3      # share of a gap covered by a stair, seen from above, for it to count as a stair's
SAME_STOREY = 1.0        # m: a room or door's lowest point within this of a storey's elevation is on that storey
CLOSE_JOINTS = 0.01      # m: closes hairline joints between wall bodies, so a corner doesn't leak
TOP_STOREY_HEIGHT = 3.0  # m: height of a recovered room on the top storey, with no storey above to reach
FLOOR_COVER = 0.5        # share of a gap a slab must cover, seen from above, to be its floor or its ceiling
MIN_HEADROOM = 1.5       # m: a slab or roof lower than this above a gap's floor is something in the room, not its ceiling
CURTAIN_CLOSE = 0.6      # m: a curtain wall's parts are joined over gaps up to twice this (its door panel), into one line
DOOR_FOOT = 0.1          # m: a curtain wall's parts starting this close to its foot stand on the floor
MIN_DOOR_PANEL = 0.03    # m2: a bridged gap at a curtain wall's foot this big, seen from above, is a door panel (0.6 m x 0.05 m)
PANEL_HEAD = 1.8         # m above the foot: a door panel is empty up to here; a bay on a sill isn't (Building A's south
                         # storefront, 2026-11-14: two 1.84 m bays either side of its real door read as panels)
MIN_PASSABLE_HEIGHT = 1.8  # m: a door lower than this is a hatch, as 05 reads it (O1 §4.5)


@dataclass
class Gap:
    storey: object       # the IfcBuildingStorey
    z0: float            # its floor: the slab under it, or the storey's elevation when no slab is found
    z1: float            # its ceiling: the underside of the slab or roof above, or the next storey's elevation
    footprint: Polygon
    status: str          # "recoverable", "no door" or "stair"


def body_on_plan(settings, product):
    """(the product's outline from above, lowest z, highest z), or None if it has no body."""
    try:
        shape = ifcopenshell.geom.create_shape(settings, product)
    except RuntimeError:
        return None
    vertices = ifcopenshell.util.shape.get_vertices(shape.geometry)
    triangles = [Polygon(vertices[face][:, :2]) for face in ifcopenshell.util.shape.get_faces(shape.geometry)]
    triangles = [t for t in triangles if t.is_valid and t.area > 1e-6]
    return (unary_union(triangles).buffer(0), float(vertices[:, 2].min()), float(vertices[:, 2].max())) if triangles else None


def bodies(f, settings, *classes):
    found = []
    for ifc_class in classes:
        for product in f.by_type(ifc_class):
            body = body_on_plan(settings, product)
            if body:
                found.append(body)
    return found


def door_positions(f, settings, unit):
    """[(point, z)] for every door. A door with no body (a doorway, or a door 04 recovered) is placed at the centre of
    the hole it fills, as 05 places it; with neither, at its insertion point, which may be a corner of the leaf."""
    positions = []
    for door in f.by_type("IfcDoor"):
        body = body_on_plan(settings, door)
        hole = next((rel.RelatingOpeningElement for rel in door.FillsVoids or []), None)
        if not body and hole is not None:
            body = body_on_plan(settings, hole)
        if body:
            positions.append((body[0].centroid, body[1]))
        else:
            x, y, z = ifcopenshell.util.placement.get_local_placement(door.ObjectPlacement)[:3, 3] * unit
            positions.append((Point(x, y), float(z)))
    return positions


def passable(door, unit):
    """01's test, so 04 recovers a room only where 05 will see a way in: not a fixed leaf, and at least as tall as a person."""
    operation = door.OperationType or getattr(ifcopenshell.util.element.get_type(door), "OperationType", None) or ""
    return "FIXED" not in operation and (door.OverallHeight or 0) * unit >= MIN_PASSABLE_HEIGHT


def slab_bodies(f, settings):
    """[(outline from above, bottom z, top z)] for every slab and roof, from the geometry iterator: create_shape gives
    stray vertices on slabs under IfcOpenShell 0.8.3 in WSL, which would put a floor at the wrong height."""
    # A stair's landings are slabs inside the IfcStair: part of the stair, neither a room's floor nor its ceiling.
    slabs = [s for s in f.by_type("IfcSlab") if not ((a := ifcopenshell.util.element.get_aggregate(s)) and a.is_a("IfcStair"))]
    slabs += f.by_type("IfcRoof")
    it = ifcopenshell.geom.iterator(settings, f, 1, include=slabs) if slabs else None
    found = []
    if it is not None and it.initialize():
        while True:
            shape = it.get()
            v = np.array(shape.geometry.verts).reshape(-1, 3)
            faces = np.array(shape.geometry.faces).reshape(-1, 3)
            triangles = [Polygon(v[t][:, :2]) for t in faces]
            triangles = [t for t in triangles if t.is_valid and t.area > 1e-6]
            if triangles and np.isfinite(v).all():
                found.append((unary_union(triangles).buffer(0), float(v[:, 2].min()), float(v[:, 2].max())))
            if not it.next():
                break
    return found


def floor_of(footprint, slabs, z0, doors=()):
    """The top of the slab a gap stands on: the highest that covers FLOOR_COVER of it, between the storey's elevation and
    SAME_STOREY above. Building A's west wing (2026-11-14) stands on a slab 0.84 m above Level 1's elevation, and its
    recovered rooms, written at the elevation, sat under the floor and missed their doors in 05."""
    tops = [top for outline, _, top in slabs if z0 - 0.05 <= top <= z0 + SAME_STOREY
            and outline.intersection(footprint).area >= FLOOR_COVER * footprint.area]
    if tops:
        return max(tops)
    # No slab under it (a stair's landing is part of the stair): it stands where the doors that reach it stand.
    # Building A's roof landing (2026-11-14): its doorway's foot is 0.52 m above Level 5's elevation.
    feet = [z for point, z in doors if footprint.distance(point) <= DOOR_REACH and z0 - 0.05 <= z <= z0 + SAME_STOREY]
    return min(feet, default=z0)


def ceiling_of(footprint, slabs, floor, fallback):
    """The underside of what is above a gap: the lowest slab or roof that covers FLOOR_COVER of it, at least
    MIN_HEADROOM above its floor; with none, the fallback (the next storey's elevation). A recovered room runs from
    floor to ceiling, so a ray straight up or down through it meets both (user, 2026-11-14)."""
    bottoms = [bottom for outline, bottom, _ in slabs if bottom >= floor + MIN_HEADROOM
               and outline.intersection(footprint).area >= FLOOR_COVER * footprint.area]
    return min(bottoms, default=fallback)


def curtain_walls(f, settings):
    """([(outline, lowest z, highest z)], [(door point, z)]) for the curtain walls. Each is one line: its plates and
    mullions joined over gaps up to 2 x CURTAIN_CLOSE. A curtain wall has no body of its own, only parts, and a
    storefront's door panel leaves a gap that would open the place it closes (Building A's entrance passage,
    2026-11-14). A gap bridged at the wall's foot is that door panel, so it counts as a door when a gap is assessed."""
    lines, doors = [], []
    for wall in f.by_type("IfcCurtainWall"):
        parts = [body_on_plan(settings, p) for p in ifcopenshell.util.element.get_decomposition(wall)]
        parts = [p for p in parts if p]
        if not parts:
            continue
        low = min(p[1] for p in parts)
        line = unary_union([p[0] for p in parts]).buffer(CURTAIN_CLOSE).buffer(-CURTAIN_CLOSE)
        lines.append((line, low, max(p[2] for p in parts)))
        at_foot = unary_union([p[0] for p in parts if p[1] <= low + DOOR_FOOT])
        doors += [(piece.centroid, low) for piece in pieces(line.difference(at_foot.buffer(0.01)))
                  if piece.area >= MIN_DOOR_PANEL
                  and not any(p[1] < low + PANEL_HEAD and p[0].intersects(piece.buffer(-0.02)) for p in parts)]
    return lines, doors


def pieces(shape):
    return list(shape.geoms) if isinstance(shape, MultiPolygon) or hasattr(shape, "geoms") else [shape]


def enclosed_holes(walls, cut):
    """The places the bodies standing at this height enclose."""
    standing = [outline for outline, z0, z1 in walls if z0 <= cut <= z1]
    if not standing:
        return []
    solid = unary_union(standing).buffer(CLOSE_JOINTS).buffer(-CLOSE_JOINTS)
    return [Polygon(ring) for part in pieces(solid) for ring in part.interiors]


def touching(piece, hole, modelled):
    """The gap grown back over ROOM_MARGIN, up to the rooms and walls around it. Without this, a gap with no wall
    beside a room stays ROOM_MARGIN away from it, and zone classification reads that as a wall."""
    grown = piece.buffer(ROOM_MARGIN, join_style="mitre").intersection(hole).difference(modelled).buffer(0)
    return max(pieces(grown), key=lambda part: part.area)


def assess(footprint, doors, stairs, z0, z1):
    """What a gap is: a stair's, reached by a door, or neither."""
    overlap = sum(footprint.intersection(outline).area for outline, low, high in stairs if low <= z1 and high >= z0)
    if overlap >= STAIR_OVERLAP * footprint.area:
        return "stair"
    near = any(footprint.distance(point) <= DOOR_REACH for point, z in doors if abs(z - z0) < SAME_STOREY)
    return "recoverable" if near else "no door"


def find(f):
    """Every gap in the IFC, storey by storey."""
    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    unit = ifcopenshell.util.unit.calculate_unit_scale(f)
    curtains, panels = curtain_walls(f, settings)
    walls = bodies(f, settings, "IfcWall", "IfcColumn", "IfcDoor", "IfcWindow") + curtains
    doors = [at for door, at in zip(f.by_type("IfcDoor"), door_positions(f, settings, unit)) if passable(door, unit)] + panels
    stairs = bodies(f, settings, "IfcStair", "IfcStairFlight", "IfcRamp", "IfcRampFlight")
    rooms = bodies(f, settings, "IfcSpace")
    storeys = sorted(f.by_type("IfcBuildingStorey"), key=lambda storey: storey.Elevation or 0)
    slabs = slab_bodies(f, settings)

    gaps = []
    for number, storey in enumerate(storeys):
        z0 = (storey.Elevation or 0) * unit
        z1 = (storeys[number + 1].Elevation or 0) * unit if number + 1 < len(storeys) else z0 + TOP_STOREY_HEIGHT
        here = [outline for outline, low, _ in rooms if abs(low - z0) < SAME_STOREY]
        modelled = unary_union(here) if here else Polygon()
        covered = modelled.buffer(ROOM_MARGIN)
        for hole in enclosed_holes(walls, z0 + CUT_HEIGHT):
            opened = hole.difference(covered).buffer(-EDGE_STRIP, join_style="mitre").buffer(EDGE_STRIP, join_style="mitre")
            for piece in pieces(opened):
                if piece.area >= MIN_GAP_AREA:
                    footprint = touching(piece, hole, modelled)
                    floor = floor_of(footprint, slabs, z0, doors)
                    top = ceiling_of(footprint, slabs, floor, z1)
                    gaps.append(Gap(storey, floor, top, footprint, assess(footprint, doors, stairs, floor, top)))
    return stack_stairs(gaps, rooms)


def stack_stairs(gaps, rooms=()):
    """A stair core is one gap per storey, one above another. Each gets a room from its floor to the floor of the next
    gap up the core, and the top one to its ceiling, so the rooms fill the core end to end (user, 2026-11-14: a door
    into a stair core joined no room on the stair's side). One tall room would have one floor height, and a door on
    an upper storey couldn't join it. A room the export already has above the core stops it too: Building A's one-storey
    west stair, with a modelled room over it, ran to the roof (12 m) before."""
    for g in gaps:
        if g.status != "stair":
            continue
        over = lambda shape: shape.intersection(g.footprint).area >= FLOOR_COVER * min(g.footprint.area, shape.area)
        above = [h.z0 for h in gaps if h.z0 > g.z0 + MIN_HEADROOM and over(h.footprint)]
        above += [low for outline, low, _ in rooms if low > g.z0 + MIN_HEADROOM and over(outline)]
        g.z1 = min([g.z1] + above)
    return gaps
