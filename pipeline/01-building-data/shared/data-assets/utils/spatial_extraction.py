"""The building's rooms and doors, out of the IFC, as data the later steps read.

What the IFC says, and nothing more: no robots, no navigation, no interpretation. Which doors are
entrances, or which rooms are circulation, is decided later (door roles, space classification).

    rooms   id, name, storey, floor height (z), area, footprint      one per IfcSpace
    doors   position, overall and clear width, passable, the rooms    one per IfcDoor: by its body, or a doorway
            (no body) by the hole it fills, marked "opening" (and "recovered" if 04 added it for a wall
            opening); and a storefront's door panel, marked "panel"
            within 0.3 m of it

Everything is in world metres, the frame TopologicPy's navigation graphs use.

write() puts it in spaces.json: {"ifc": source file, "rooms": [...], "doors": [...]}.
"""

import json
from pathlib import Path

import numpy as np

import ifcopenshell
import ifcopenshell.geom
import ifcopenshell.util.element as element
import ifcopenshell.util.shape as shape_util
import ifcopenshell.util.unit as unit
from shapely import STRtree
from shapely import MultiPoint
from shapely.geometry import Point, Polygon
from shapely.ops import nearest_points, unary_union

FRAME, LEAF = 0.025, 0.05     # m: door frame and leaf, taken off the overall width for the clear one (O1 §4.5)
MIN_PASSABLE_HEIGHT = 1.8     # m: a door lower than this is a hatch (O1 §4.5)
DOOR_REACH = 0.3              # m: a door joins the rooms whose footprints come this close to it
ACROSS_REACH = 1.0            # m: ... and, if that finds fewer than two, the room across the wall within this. Rooms
                              # stop at a wall's faces: a door mid-wall is half the wall from each (Building A, with
                              # finish layers: 0.3-0.45 m), a door at one face the whole wall from the far one (0.8 m)
STAIR_RISE = 1.0              # m: a flight rising this much is a stair, not a few steps (Building A's corridor steps: 0.4-0.6 m)
STAIR_IN_ROOM = 0.3           # share of a flight's plan a room holds, at its floor, for the flight to stand in it
STEPS_REACH = 1.0             # m: a stair flight this close to a door can lead from it to a room at another level
STEPS_FOOT = 0.3              # m: the flight's foot within this of the room's floor, touching the room (within 0.15 m)
STEPS_HEAD = 0.5              # m: and its head within this of the door's foot
ACROSS = -0.3                 # cosine: a room is across the door from the first when their directions from it are at
                              # least ~107 degrees apart; a room beside the door, along a corridor, is not
SAME_LEVEL = 0.5              # m: ... and whose floor is this close to the door's foot
# A storefront's door panel, as 04 finds it (01-building-data/shared/data-healing/utils/space_gaps.py, the same values): a curtain wall's
# parts joined over gaps up to 2 x CURTAIN_CLOSE, and a bridged gap at its foot of at least MIN_DOOR_PANEL.
CURTAIN_CLOSE = 0.6           # m
DOOR_FOOT = 0.1               # m: parts starting this close to the curtain wall's foot stand on the floor
MIN_DOOR_PANEL = 0.03         # m2
PANEL_HEAD = 1.8              # m above the foot: a door panel is empty up to here; a bay on a sill isn't (Building A's
                              # south storefront, 2026-11-14: two 1.84 m bays either side of its real door read as panels)


def storey(product):
    """The name of the storey a product stands on, through any containers or assemblies."""
    parent = element.get_container(product) or element.get_aggregate(product)
    while parent is not None and not parent.is_a("IfcBuildingStorey"):
        parent = element.get_aggregate(parent)
    return parent.Name if parent else None


def footprint_json(footprint):
    """A footprint as its outline's points: one ring, or a list of rings for a room in pieces."""
    if footprint.geom_type == "Polygon":
        return list(footprint.exterior.coords)
    return [list(p.exterior.coords) for p in footprint.geoms]


def extract(ifc_path):
    """{"ifc", "rooms", "doors"} for one IFC; footprints still as shapely shapes."""
    f = ifcopenshell.open(str(ifc_path))
    scale = unit.calculate_unit_scale(f)
    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)

    def geometry(product):
        s = ifcopenshell.geom.create_shape(settings, product)
        return shape_util.get_vertices(s.geometry), shape_util.get_faces(s.geometry)

    rooms = []
    for space in f.by_type("IfcSpace"):
        v, faces = geometry(space)
        triangles = [Polygon(v[t][:, :2]) for t in faces]
        footprint = unary_union([t for t in triangles if t.area > 1e-6]).buffer(0)
        rooms.append(dict(id=f"R{space.Name}", name=space.LongName or space.Name, storey=storey(space),
                          z=float(v[:, 2].min()), area=round(footprint.area, 2), footprint=footprint,
                          global_id=space.GlobalId)
                     | ({"recovered": True} if element.get_pset(space, "Pset_SpaceRecovery") else {})
                     | ({"stair": True} if (element.get_pset(space, "Pset_SpaceRecovery") or {}).get("Stair") else {})
                     | ({"lift": True} if (element.get_pset(space, "Pset_SpaceRecovery") or {}).get("Lift") else {}))

    doors = []
    for door in f.by_type("IfcDoor"):
        overall = (door.OverallWidth or 0) * scale
        operation = door.OperationType or getattr(element.get_type(door), "OperationType", None) or ""
        leafless = operation in ("", "NOTDEFINED") and overall == 0
        try:
            v, _ = geometry(door)
            opening = False
        except RuntimeError:
            # A door with no body is a doorway: Revit's door-opening families have no leaf or frame, so nothing
            # solid is exported, only the hole they fill. Checked 2026-11-14 on every case: all 232 such doors
            # are opening families filling an IfcOpeningElement (Building A 90, Building J 78). Placed by that hole.
            hole = next((rel.RelatingOpeningElement for rel in door.FillsVoids or []), None)
            try:
                v, _ = geometry(hole) if hole else (None, None)
            except RuntimeError:
                v = None
            if v is None:
                continue                       # neither a body nor a hole: nowhere to put it
            opening = True
        centre = v.mean(axis=0)
        passable = "FIXED" not in operation and (door.OverallHeight or 0) * scale >= MIN_PASSABLE_HEIGHT
        clear = overall if leafless or opening else max(overall - FRAME - LEAF, 0)
        doors.append(dict(id=f"D{door.id()}", name=door.Name, storey=storey(door), operation=operation,
                          overall=round(overall, 3), clear=round(clear, 3), passable=passable,
                          x=float(centre[0]), y=float(centre[1]), z=float(v[:, 2].min()),
                          external=bool(element.get_pset(door, "Pset_DoorCommon", "IsExternal")), normal=across(v))
                     | ({"opening": True} if opening else {})
                     | ({"recovered": True} if element.get_pset(door, "Pset_DoorRecovery") else {}))

    doors += door_panels(f, geometry, doors)
    flights = stair_flights(f)
    for r in rooms:
        # A stair stands in it: a stair core's room, whoever made it (user, 2026-11-15: Building A's R71 and R95, over the
        # west stair, came from the export, and only rooms 04 recovered carried "stair").
        if not r.get("stair") and any(high - low >= STAIR_RISE and low < r["z"] + SAME_LEVEL and high > r["z"]
                                       and outline.intersection(r["footprint"]).area >= STAIR_IN_ROOM * outline.area
                                       for outline, low, high in flights):
            r["stair"] = True

    tree = STRtree([r["footprint"] for r in rooms])
    for d in doors:
        p = Point(d["x"], d["y"])
        d["rooms"] = sorted(rooms[int(i)]["id"] for i in tree.query(p.buffer(DOOR_REACH))
                            if abs(rooms[int(i)]["z"] - d["z"]) < SAME_LEVEL
                            and rooms[int(i)]["footprint"].distance(p) < DOOR_REACH)
        if len(d["rooms"]) < 2:
            d["rooms"] = across_the_wall(d, p, rooms, tree)
        if len(d["rooms"]) < 2:
            down = down_the_steps(d, p, rooms, flights)
            if down:
                d["rooms"] = sorted(d["rooms"] + [down["id"]])
                d["steps"] = {down["id"]: round(down["z"] - d["z"], 2)}
    return dict(ifc=ifc_path.name, rooms=rooms, doors=doors)


def across_the_wall(d, p, rooms, tree):
    """The rooms a door joins when DOOR_REACH found fewer than two: the nearest room within ACROSS_REACH, and the
    nearest clearly on the other side of the door from it (ACROSS). Only across: a room beside the door (along a corridor) is on the
    same side as the first, and isn't joined."""
    near = sorted((rooms[int(i)]["footprint"].distance(p), int(i)) for i in tree.query(p.buffer(ACROSS_REACH))
                  if abs(rooms[int(i)]["z"] - d["z"]) < SAME_LEVEL and rooms[int(i)]["footprint"].distance(p) < ACROSS_REACH)
    if not near:
        return []
    first = rooms[near[0][1]]

    def side(r):
        """The unit direction from the door to a room: to its nearest point, or to its centre when the door's centre is
        inside it (Building A's D1017 and D1019 stand inside the room on one side, 2026-11-14)."""
        v = np.subtract(nearest_points(r["footprint"], p)[0].coords[0], p.coords[0])
        if np.hypot(*v) < 1e-3:
            v = np.subtract(r["footprint"].representative_point().coords[0], p.coords[0])
        n = np.hypot(*v)
        return v / n if n else v

    a = side(first)
    across = [rooms[i] for _, i in near[1:] if np.dot(side(rooms[i]), a) < ACROSS]
    return sorted([first["id"]] + ([across[0]["id"]] if across else []))


def stair_flights(f):
    """[(plan outline, lowest z, highest z)] for every stair flight, from the geometry iterator: create_shape gave
    stray vertices on stair flights under IfcOpenShell 0.8.3 in WSL (02a's note)."""
    flights = f.by_type("IfcStairFlight")
    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    out = []
    it = ifcopenshell.geom.iterator(settings, f, 1, include=flights) if flights else None
    if it is not None and it.initialize():
        while True:
            v = np.array(it.get().geometry.verts).reshape(-1, 3)
            if len(v) >= 3 and np.isfinite(v).all():
                out.append((MultiPoint(v[:, :2]).convex_hull, float(v[:, 2].min()), float(v[:, 2].max())))
            if not it.next():
                break
    return out


def down_the_steps(d, p, rooms, flights):
    """The room a door reaches by a short stair, when it has fewer than two at its own level: the room at a flight's
    foot, for a flight within STEPS_REACH of the door whose head is at the door's foot. Building A (2026-11-14): the east
    stair core's doorway is 0.97 m above the corridor, with steps between them; the join records that height."""
    joined = set(d["rooms"])
    for outline, low, high in flights:
        if outline.distance(p) > STEPS_REACH or abs(high - d["z"]) > STEPS_HEAD:
            continue
        foot = [r for r in rooms if r["id"] not in joined and abs(r["z"] - low) < STEPS_FOOT
                and r["footprint"].distance(outline) < 0.15]
        if foot:
            return min(foot, key=lambda r: r["footprint"].distance(p))
    return None


def across(points):
    """The unit direction straight through a door, [x, y]: across the short side of its smallest rotated box seen from
    above (its body, the hole it fills, or a panel's gap). None when the shape gives none."""
    rect = MultiPoint([p[:2] for p in points]).minimum_rotated_rectangle
    if rect.geom_type != "Polygon":
        return None
    a, b, _, d = [np.array(c) for c in list(rect.exterior.coords)[:4]]
    short = b - a if np.linalg.norm(b - a) < np.linalg.norm(d - a) else d - a
    n = np.linalg.norm(short)
    return [round(float(short[0] / n), 4), round(float(short[1] / n), 4)] if n > 1e-6 else None


def door_panels(f, geometry, doors):
    """A doorway for each door panel of a curtain wall: the gap at its foot that its plates and mullions leave, which
    the IFC holds no IfcDoor for. Building A's entrance passage (2026-11-14) is closed by two storefronts, entered only
    through their panels; 04 recovers the vestibule between them by these panels, and without them here it had no door.

    Id D<curtain wall step id>-<n> (later steps read the IFC element from the part before the dash), marked "opening"
    and "panel"; its clear width is the gap's length. A gap where an IfcDoor already stands is that door, not a panel."""
    out = []
    for wall in f.by_type("IfcCurtainWall"):
        parts = []
        for part in element.get_decomposition(wall):
            if part.is_a("IfcDoor"):
                continue
            try:
                v, faces = geometry(part)
            except RuntimeError:
                continue
            outline = unary_union([t for t in (Polygon(v[t][:, :2]) for t in faces) if t.area > 1e-6]).buffer(0)
            if not outline.is_empty:
                parts.append((outline, float(v[:, 2].min()), float(v[:, 2].max())))
        if not parts:
            continue
        low = min(p[1] for p in parts)
        line = unary_union([p[0] for p in parts]).buffer(CURTAIN_CLOSE).buffer(-CURTAIN_CLOSE)
        foot = unary_union([p[0] for p in parts if p[1] <= low + DOOR_FOOT]).buffer(0.01)
        gaps = line.difference(foot)
        gaps = [g for g in getattr(gaps, "geoms", [gaps]) if g.geom_type == "Polygon" and g.area >= MIN_DOOR_PANEL]
        gaps = [g for g in gaps if not any(g.distance(Point(d["x"], d["y"])) < DOOR_REACH for d in doors)
                and not any(p[1] < low + PANEL_HEAD and p[0].intersects(g.buffer(-0.02)) for p in parts)]
        for n, gap in enumerate(gaps, 1):
            box = list(gap.minimum_rotated_rectangle.exterior.coords)
            width = max(Point(box[0]).distance(Point(box[1])), Point(box[1]).distance(Point(box[2])))
            out.append(dict(id=f"D{wall.id()}-{n}", name=f"{wall.Name} door panel {n}", storey=storey(wall), operation="",
                            overall=round(width, 3), clear=round(width, 3), passable=True,
                            x=float(gap.centroid.x), y=float(gap.centroid.y), z=low, normal=across(list(gap.exterior.coords)),
                            external=bool(element.get_pset(wall, "Pset_CurtainWallCommon", "IsExternal")), opening=True, panel=True))
    return out


SCHEMA = Path(__file__).parents[1] / "model" / "spaces.schema.json"


def write(spaces, case_dir):
    """Writes case_dir/spaces.json, footprints as points, after checking it against model/spaces.schema.json: a file
    that doesn't match the schema later steps read is never written."""
    import jsonschema
    rooms = [r | {"footprint": footprint_json(r["footprint"])} for r in spaces["rooms"]]
    out = json.loads(json.dumps(spaces | {"rooms": rooms}))         # as it will be read back
    errors = sorted(jsonschema.Draft202012Validator(json.load(open(SCHEMA))).iter_errors(out), key=lambda e: list(e.path))
    if errors:
        raise SystemExit(f"spaces.json for {spaces['ifc']} doesn't match {SCHEMA.name}; nothing written:\n  "
                         + "\n  ".join(f"{'/'.join(map(str, e.path))}: {e.message}" for e in errors[:10]))
    case_dir.mkdir(parents=True, exist_ok=True)
    json.dump(out, open(case_dir / "spaces.json", "w"), indent=1)
    return case_dir / "spaces.json"

