"""A synthetic building: an IFC4 building with every edge case placed on purpose, and its right answers.

It stands in for steps 01-03 (Revit): it writes an IFC where 04 looks for a case, so 04 -> 13 run on it like on a
real building. Each edge case sits at a known element, and `expected.json` says, before anything runs, what each
step should find there for each robot class. A real building that behaves oddly can then be told apart from a
pipeline that is wrong.

    layout (plain data)  --ifcopenshell-->  <case>.ifc      (where 04 reads a case)
                         ------------------>  expected.json  (beside it: each edge case, its elements, its answers)

The frame: about 36 x 14 m, four floors of flats and a roof level, a central corridor, two half-turn stair cores
at the ends (A to the roof, B to Level 4), five flats a floor, and one lift, so the lift features can be judged.

    x 0       4                15        21                 32      36
 14 ┌───────┬───────────────┬──┬────────────────────────┬───────┐
    │       │ N1 (L1: rear  │R │ N2                     │       │      R  riser shaft, no door (edge case 14)
    │ core  │ lobby 4-8)    │  │ (L4: only via core A)  │ core  │      L  lift shaft
7.2 │  B    ├───────────────┴L─┴────────────────────────┤  A    │
5.6 │       │ corridor (L2: duct pinch at x 24)          │       │
    │       ├──────────┬──────────┬───────────────────────┤       │
    │       │ S1       │ S2 (L1: entrance lobby,        │ S3    │
  0 └───────┴──────────┴─ vestibule; L3: dead-end store) ┴───────┘

Walls are 0.2 m on the grid lines, slabs 0.2 m under each floor, storeys 3.05 m apart. Bodies are
plain extrusions in a "Body" context and placed in world coordinates: 03's TopologicPy reader drops facesets inside
mapped items, and 04 would tessellate any boolean.

Writes <outputs>/01-building-data/ifc/<case>/<case>.ifc and expected.json.

    python synthetic_building.py             # write the IFC and expected.json
    python synthetic_building.py --dry-run   # list the edge cases, write nothing
    python ../../02-building-analysis/run_building_analysis.py "SYN - Synthetic Building"   # then 04 -> 02d, see docs/synthetic-building.md

Where to change it: LAYOUT constants and the `storey_plan` function hold every room and door; EDGE_CASES says what
each is for. Needs 00's robot-classes.json for the class limits the expected answers are computed from.
"""

import argparse
import json
import sys
import time
from pathlib import Path

import ifcopenshell
import ifcopenshell.api as api
import ifcopenshell.api.aggregate      # noqa: F401  0.8 loads each api module only when imported
import ifcopenshell.api.context        # noqa: F401
import ifcopenshell.api.project        # noqa: F401
import ifcopenshell.api.pset           # noqa: F401
import ifcopenshell.api.root           # noqa: F401
import ifcopenshell.api.spatial        # noqa: F401
import ifcopenshell.api.unit           # noqa: F401
import ifcopenshell.guid
from shapely.geometry import LineString, MultiPolygon, box
from shapely.geometry.polygon import orient
from shapely.ops import unary_union

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))   # pipeline/: pipeline_outputs
from pipeline_outputs import outputs  # noqa: E402

CASE = "SYN - Synthetic Building"
OUT = outputs("01-building-data/ifc") / CASE
ROBOT_CLASSES = outputs("00-frameworks/robot") / "robot-classes.json"

# ---------------------------------------------------------------- layout (m)
STOREY_H = 3.05            # floor to floor
LEVELS = ["Level 1", "Level 2", "Level 3", "Level 4", "Level 5"]   # Level 5 is the roof: core A's head only
WALL = 0.2                 # every wall, centred on a grid line
SLAB = 0.2                 # under each floor
CLEAR_H = STOREY_H - SLAB  # wall and room height
DOOR_H = 2.1               # leaf height: above 01's 1.8 m passable limit
FRAME = 0.075              # 05: clear width = overall - 0.075 (O1 §4.5), so overall = clear + FRAME
STD_DOOR = 0.80            # clear, m: an ordinary door every class fits (widest D1 limit is 0.67)
CORRIDOR = (5.6, 7.2)      # y of the corridor's walls: 1.4 m inside
CORE_Y = (3.6, 11.0)       # both cores
CORE_B, CORE_A = (0.0, 4.0), (32.0, 36.0)
LIFT = (16.0, 18.0, 7.2, 9.0)          # shaft, wall lines
RISER = (16.0, 18.0, 9.0, 14.0)        # riser shaft: a room with no door
CAR = (16.45, 17.55, 7.35, 8.85)       # lift car body, 1.1 x 1.5 m: L4 reads it as W x D
LANDING_D = 1.4            # half-landing depth

# Stair cores: risers chosen to split the climbing classes. Core B's 0.169 m every climber takes (C4 0.30,
# C5 0.20, C6 0.196, C7 0.20); core A's 0.218 m only C4. Equal flights, so the half-landing sits at mid-height.
CORES = {
    "B": dict(x=CORE_B, risers=18, tread=0.28, top="Level 4"),
    "A": dict(x=CORE_A, risers=14, tread=0.26, top="Level 5"),
}

# Edge-case values, each straddling a class limit from 00 (C1 0.61, C2 0.65, C3 0.67, C4 0.54 ... for D1).
NARROW_DOORS = {("Level 1", "S1"): 0.53, ("Level 1", "S3"): 0.60, ("Level 2", "S1"): 0.63, ("Level 2", "S3"): 0.66}
THRESHOLDS = {"S1": 0.0, "S2": 0.015, "S3": 0.025, "N1": 0.12, "N2": 0.18}   # Level 2 front doors, m
REAR_STOOP = 0.18          # m: rear entrance above the paving, no way down: C6 and C7 only (P4)
SPLIT_STEP = 0.19          # m: Level 3 N1 bedroom raised: C6 (0.196) and C7 (0.20) only (P4)
VESTIBULE_D = 0.9          # m door to door, as 02d measures D3 (not wall to wall): C5 (0.93) fails, C4 (0.87) passes;
                           # C2 and C3 open doors themselves, so 02d adds the leaf's swing and they fail too
STORE_W = 1.2              # wall lines of the Level 3 dead-end store: 1.0 m inside, C4 (1.03) and C5 (1.09) can't turn
PINCH_FREE = 0.9           # m left beside the Level 2 duct casing: one body, not two

EDGE_CASES = {
    "EC01": "door clear widths at the class limits: 0.53, 0.60, 0.63, 0.66 m (D1)",
    "EC02": "front-door thresholds 0, 15, 25, 120, 180 mm on Level 2 (P3)",
    "EC03": "rear entrance on a 0.18 m stoop with no way down (P4)",
    "EC04": "main entrance flush with the paving, through a 0.9 m vestibule (P4, D3)",
    "EC05": "core A risers 0.218 m, core B 0.169 m (S1)",
    "EC06": "split level: Level 3 N1 bedroom 0.19 m up (P4)",
    "EC07": "dead-end store 1.0 m wide on Level 3 (P2)",
    "EC08": "corridor pinched to 0.9 m by a duct casing on Level 2 (P1; two bodies can't pass)",
    "EC09": "Level 4 S3 reachable only through core A (single route)",
    "EC10": "Level 3 flats reachable by both cores (redundant routes)",
    "EC11": "one lift, Levels 1-4, 0.80 m door, 1.1 x 1.5 m car (L1, L2, L4)",
    "EC12": "riser shaft rooms with no door, every floor (never reached)",
    "EC13": "a 0.5 m cupboard door on Level 1 N1 (D1 for every class)",
    "EC14": "core A's ground-floor door to the street (fire escape, not an entrance)",
    "EC15": "1.33 m headroom under each half-landing, in every core room (P5; found on the first run, kept)",
}
HEADROOM_UNDER_LANDING = 1.33   # m: measured by 02d on the first run (2026-11-28), half-landing underside over the floor


# ---------------------------------------------------------------- plan

def flat(rooms, doors, level, tag, x0, x1, side, front_clear=STD_DOOR, bed_clear=STD_DOOR, studio=False):
    """Rooms and doors of one flat between x0 and x1 on the south (y 0-5.6) or north (y 7.2-14) side."""
    south = side == "S"
    y_in, y_out = (CORRIDOR[0], 0.0) if south else (CORRIDOR[1], 14.0)
    lo, hi = sorted((y_in, y_out))
    if studio:
        y_bath = lo + 2.4 if south else hi - 2.4
        rooms.append(room(level, f"{tag} living", x0, x1, *sorted((y_bath, y_in)), flat=tag))
        rooms.append(room(level, f"{tag} bath", x0, x1, *sorted((y_bath, y_out)), flat=tag))
        doors.append(door(level, f"{tag} front", x0 + 1.2, y_in, "x", front_clear, front=tag))
        doors.append(door(level, f"{tag} bath", x0 + 1.2, y_bath, "x", STD_DOOR))
        return
    m = round(x0 + (x1 - x0) * 0.55, 2)
    y_bath = lo + 2.4 if south else hi - 2.6
    rooms.append(room(level, f"{tag} living", x0, m, lo, hi, flat=tag))
    rooms.append(room(level, f"{tag} bedroom", m, x1, *sorted((y_bath, y_in)), flat=tag))
    rooms.append(room(level, f"{tag} bath", m, x1, *sorted((y_bath, y_out)), flat=tag))
    doors.append(door(level, f"{tag} front", x0 + 1.2, y_in, "x", front_clear, front=tag))
    doors.append(door(level, f"{tag} bedroom", m, (y_bath + y_in) / 2, "y", bed_clear))
    doors.append(door(level, f"{tag} bath", m + 1.0, y_bath, "x", STD_DOOR))


def room(level, name, x0, x1, y0, y1, **extra):
    return dict(level=level, name=name, rect=(x0, y0, x1, y1), **extra)


def door(level, name, x, y, along, clear, **extra):
    """A door on the wall line through (x, y), the wall running along "x" or "y"."""
    return dict(level=level, name=name, x=x, y=y, along=along, clear=clear, **extra)


def storey_plan(level):
    """(rooms, doors) of one storey. Every edge case is placed here."""
    rooms, doors = [], []
    i = LEVELS.index(level)
    for core, c in CORES.items():
        if i <= LEVELS.index(c["top"]):
            rooms.append(room(level, f"core {core}", *c["x"], *CORE_Y, core=core))
    if level == "Level 5":
        return rooms, doors

    corridor_x1 = CORE_A[0]
    rooms.append(room(level, "corridor", CORE_B[1], corridor_x1, *CORRIDOR, circulation=True))
    doors.append(door(level, "core B", CORE_B[1], 6.4, "y", 1.0))
    if level != "Level 4":                     # EC09: on Level 4 core A opens onto S3 only, not the corridor
        doors.append(door(level, "core A", CORE_A[0], 6.4, "y", 1.0))
    rooms.append(room(level, "lift", *LIFT, lift=True))
    doors.append(door(level, "Elevator door", 17.0, LIFT[2], "x", 0.80, lift=True))
    rooms.append(room(level, "riser shaft", *RISER))                    # EC12: no door

    # South side
    flat(rooms, doors, level, f"{level[-1]}.S1", 4.0, 15.0, "S", bed_clear=NARROW_DOORS.get((level, "S1"), STD_DOOR))
    if level == "Level 1":                                              # EC04: entrance lobby and vestibule
        rooms.append(room(level, "vestibule", 15.0, 21.0, 0.0, VESTIBULE_D, circulation=True))
        rooms.append(room(level, "entrance lobby", 15.0, 21.0, VESTIBULE_D, CORRIDOR[0], circulation=True))
        doors.append(door(level, "main entrance", 18.0, 0.0, "x", 1.0, external=True))
        doors.append(door(level, "vestibule inner", 18.0, VESTIBULE_D, "x", 1.0))
        doors.append(door(level, "lobby", 18.0, CORRIDOR[0], "x", 1.5))
    elif level == "Level 3":                                            # EC07: dead-end store
        rooms.append(room(level, "store passage", 15.0, 15.0 + STORE_W, 0.0, CORRIDOR[0], circulation=True))
        doors.append(door(level, "store", 15.0 + STORE_W / 2, CORRIDOR[0], "x", STD_DOOR))
        flat(rooms, doors, level, "3.S2", 15.0 + STORE_W, 21.0, "S", studio=True)
    else:
        flat(rooms, doors, level, f"{level[-1]}.S2", 15.0, 21.0, "S", studio=True)
    flat(rooms, doors, level, f"{level[-1]}.S3", 21.0, CORE_A[0], "S", bed_clear=NARROW_DOORS.get((level, "S3"), STD_DOOR))
    if level == "Level 4":                     # EC09: S3's only door is from core A's floor landing
        front = next(d for d in doors if d.get("front") == "4.S3")
        front.update(x=CORE_A[0], y=4.6, along="y", name="4.S3 front (from core A)")

    # North side
    if level == "Level 1":                     # EC03: rear lobby on a stoop; EC13: a cupboard in N1
        rooms.append(room(level, "rear lobby", 4.0, 8.0, CORRIDOR[1], 14.0, circulation=True))
        doors.append(door(level, "rear entrance", 6.0, 14.0, "x", 0.9, external=True))
        doors.append(door(level, "rear lobby", 6.0, CORRIDOR[1], "x", 0.9))
        flat(rooms, doors, level, "1.N1", 8.0, 16.0, "N")
        bed = next(r for r in rooms if r["name"] == "1.N1 bedroom")
        x0, y0, x1, y1 = bed["rect"]
        bed["rect"] = (x0, y0, x1, 12.8)
        rooms.append(room(level, "1.N1 cupboard", x0, x1, 12.8, 14.0, flat="1.N1"))
        doors.append(door(level, "1.N1 cupboard", (x0 + x1) / 2, 12.8, "x", 0.50))
    else:
        flat(rooms, doors, level, f"{level[-1]}.N1", 4.0, 16.0, "N")
    flat(rooms, doors, level, f"{level[-1]}.N2", 18.0, CORE_A[0], "N")

    if level == "Level 1":                     # EC14: core A's street door
        doors.append(door(level, "core A street", CORE_A[1], 5.0, "y", 1.0, external=True))
    if level == "Level 2":                     # EC02: thresholds on every front door
        for d in doors:
            if d.get("front"):
                d["threshold"] = THRESHOLDS[d["front"].split(".")[1]]
    if level == "Level 3":                     # EC06: the raised bedroom
        next(r for r in rooms if r["name"] == "3.N1 bedroom")["raised"] = SPLIT_STEP
    return rooms, doors


# ---------------------------------------------------------------- IFC helpers

class Writer:
    """The open IFC file, its Body context, and the few geometry helpers every element uses."""

    def __init__(self):
        self.f = api.project.create_file(version="IFC4")
        self.project = api.root.create_entity(self.f, ifc_class="IfcProject", name=CASE)
        length = api.unit.add_si_unit(self.f, unit_type="LENGTHUNIT")
        area = api.unit.add_si_unit(self.f, unit_type="AREAUNIT")
        volume = api.unit.add_si_unit(self.f, unit_type="VOLUMEUNIT")
        api.unit.assign_unit(self.f, units=[length, area, volume])
        model = api.context.add_context(self.f, context_type="Model")
        self.body = api.context.add_context(self.f, context_type="Model", context_identifier="Body",
                                            target_view="MODEL_VIEW", parent=model)
        self.origin = self.f.createIfcAxis2Placement3D(self.f.createIfcCartesianPoint((0.0, 0.0, 0.0)))

    def place(self, product, z=0.0):
        pt = self.f.createIfcCartesianPoint((0.0, 0.0, float(z)))
        product.ObjectPlacement = self.f.createIfcLocalPlacement(None, self.f.createIfcAxis2Placement3D(pt))

    def profile(self, poly):
        ring = lambda coords: self.f.createIfcPolyline([self.f.createIfcCartesianPoint((float(x), float(y)))
                                                        for x, y in list(coords)[:-1] + [list(coords)[0]]])
        if poly.interiors:
            return self.f.createIfcArbitraryProfileDefWithVoids("AREA", None, ring(poly.exterior.coords),
                                                                [ring(r.coords) for r in poly.interiors])
        return self.f.createIfcArbitraryClosedProfileDef("AREA", None, ring(poly.exterior.coords))

    def solids(self, shape, z0, height):
        """[IfcExtrudedAreaSolid]: shape (a Polygon or MultiPolygon in plan) from z0 up by height."""
        polys = list(shape.geoms) if isinstance(shape, MultiPolygon) else [shape]
        pos = self.f.createIfcAxis2Placement3D(self.f.createIfcCartesianPoint((0.0, 0.0, float(z0))))
        up = self.f.createIfcDirection((0.0, 0.0, 1.0))
        # Outlines counter-clockwise, holes clockwise, and no collinear points: a wall outline with a point midway
        # along a side triangulated with a stray vertex at the origin (2026-11-28: every wall's mesh reached x = 0,
        # and 03's floor leaked through the partitions).
        return [self.f.createIfcExtrudedAreaSolid(self.profile(orient(p.buffer(0).simplify(0), 1.0)), pos, up,
                                                  float(height)) for p in polys if p.area > 1e-6]

    def body_of(self, product, items):
        if not items:
            raise RuntimeError(f"{product.is_a()} {product.Name}: no geometry, the plan has an empty shape there")
        rep = self.f.createIfcShapeRepresentation(self.body, "Body", "SweptSolid", items)
        product.Representation = self.f.createIfcProductDefinitionShape(None, None, [rep])
        self.place(product)

    def element(self, ifc_class, name, container, items, **attrs):
        e = api.root.create_entity(self.f, ifc_class=ifc_class, name=name)
        for k, v in attrs.items():
            setattr(e, k, v)
        self.body_of(e, items)
        api.spatial.assign_container(self.f, relating_structure=container, products=[e])
        return e


def inner(rect):
    """The room's floor inside its walls: the grid rectangle less half a wall each side."""
    x0, y0, x1, y1 = rect
    h = WALL / 2
    return box(x0 + h, y0 + h, x1 - h, y1 - h)


def shapely_segments(lines):
    """[LineString]: each straight two-point piece of a (multi)line, after unary_union split it at every crossing."""
    out = []
    for line in getattr(lines, "geoms", [lines]):
        c = list(line.coords)
        out += [LineString([c[i], c[i + 1]]) for i in range(len(c) - 1)]
    return out


def door_gap(d, depth=WALL + 0.1):
    w = d["clear"] + FRAME
    if d["along"] == "x":
        return box(d["x"] - w / 2, d["y"] - depth / 2, d["x"] + w / 2, d["y"] + depth / 2)
    return box(d["x"] - depth / 2, d["y"] - w / 2, d["x"] + depth / 2, d["y"] + w / 2)


# ---------------------------------------------------------------- build

def build():
    """(ifc file, expected-ids) for the whole building: {room or door key: IFC id}."""
    w = Writer()
    f = w.f
    site = api.root.create_entity(f, ifc_class="IfcSite", name="Site")
    building = api.root.create_entity(f, ifc_class="IfcBuilding", name="Synthetic Building")
    api.aggregate.assign_object(f, relating_object=w.project, products=[site])
    api.aggregate.assign_object(f, relating_object=site, products=[building])
    w.place(site)
    w.place(building)
    storeys = {}
    for i, level in enumerate(LEVELS):
        s = api.root.create_entity(f, ifc_class="IfcBuildingStorey", name=level)
        s.Elevation = i * STOREY_H       # 07 reads the placement z, 02d the Elevation: kept equal
        w.place(s, i * STOREY_H)
        storeys[level] = s
    api.aggregate.assign_object(f, relating_object=building, products=list(storeys.values()))

    ids = dict(rooms={}, doors={}, stairs={}, lift=None, proxies={})
    space_no = 0
    lift_rooms = []
    for i, level in enumerate(LEVELS):
        z = i * STOREY_H
        st = storeys[level]
        rooms, doors = storey_plan(level)

        # Floor: one slab per room on its grid rectangle (so slabs meet under the walls and the doorways), none in the
        # lift shaft, and in a core above Level 1 only the floor landing south of the stairwell the flights rise into.
        # One plain rectangle each, as Revit writes floors: 07 found walkable floor at the slab *bottoms* too when a
        # storey was one slab with holes (2026-11-28, levels at -0.20 and 0.00 m), and lost the walls' cut with it.
        for r in rooms:
            if r.get("lift"):
                continue
            x0, y0, x1, y1 = r["rect"]
            if r.get("core") and level != "Level 1":
                y1 = CORRIDOR[1]
            w.element("IfcSlab", f"Floor:{r['name']}:{level}", st, w.solids(box(x0, y0, x1, y1), z - SLAB, SLAB),
                      PredefinedType="FLOOR")
        for r in rooms:
            if r.get("raised"):                                          # EC06: a raised floor on the slab
                w.element("IfcSlab", f"Raised floor:{r['name']}", st, w.solids(inner(r["rect"]), z, r["raised"]),
                          PredefinedType="FLOOR")

        # Walls: every room edge on its grid line, 0.2 m thick, with a gap at each door and a lintel over it. One
        # IfcWall per straight piece: a storey's walls as one mesh with holes cut to nothing at body height in 07
        # (2026-11-28: no obstacle on Level 1, the whole storey one free polygon), where Revit's one-wall-per-wall works.
        edges = []
        for r in rooms:
            x0, y0, x1, y1 = r["rect"]
            edges += [LineString([(x0, y0), (x1, y0)]), LineString([(x1, y0), (x1, y1)]),
                      LineString([(x1, y1), (x0, y1)]), LineString([(x0, y1), (x0, y0)])]
        gaps = unary_union([door_gap(d) for d in doors])
        pieces = []
        for seg in shapely_segments(unary_union(edges)):
            body = seg.buffer(WALL / 2, cap_style=3, join_style=2).difference(gaps)
            pieces += [p for p in getattr(body, "geoms", [body]) if p.area > 1e-4]
        for k, p in enumerate(pieces):
            w.element("IfcWall", f"Wall:{level}:{k}", st, w.solids(p, z, CLEAR_H))
        for d in doors:
            w.element("IfcWall", f"Lintel:{d['name']}:{level}", st,
                      w.solids(door_gap(d, depth=WALL), z + DOOR_H, CLEAR_H - DOOR_H))

        # Rooms: a space per room from its floor up, numbered 1, 2, ... (05 makes the id R<Name>).
        for r in rooms:
            space_no += 1
            lift = r.get("lift")
            sp = api.root.create_entity(f, ifc_class="IfcSpace", name=str(space_no))
            sp.LongName = f"{r['name']} ({level})" if not lift else f"Lift ({level})"
            raised = r.get("raised", 0.0)
            w.body_of(sp, w.solids(inner(r["rect"]), z + raised, CLEAR_H - raised))
            api.aggregate.assign_object(f, relating_object=st, products=[sp])
            ids["rooms"][f"{level}/{r['name']}"] = f"R{space_no}"
            if lift:
                lift_rooms.append(sp)

        # Doors: a thin leaf box (05 takes the door's normal from its short side), with OverallWidth and Height.
        for n, d in enumerate(doors):
            overall = round(d["clear"] + FRAME, 3)
            leaf = door_gap(d, depth=0.05)
            e = w.element("IfcDoor", f"{'Elevator Door' if d.get('lift') else 'Door-Single'}:{d['name']}:{level}", st,
                          w.solids(leaf, z, DOOR_H), OverallWidth=overall, OverallHeight=DOOR_H,
                          PredefinedType="DOOR", OperationType="SINGLE_SWING_LEFT", Tag=f"{level[-1]}{n:02d}")
            api.pset.edit_pset(f, pset=api.pset.add_pset(f, product=e, name="Pset_DoorCommon"),
                               properties=dict(IsExternal=bool(d.get("external"))))
            if "threshold" in d:                                         # EC02: read by 02d's _threshold
                lining = f.createIfcDoorLiningProperties(ifcopenshell.guid.new(), None, f"Lining {d['name']}", None,
                                                         None, None, None, float(d["threshold"]))
                f.createIfcRelDefinesByProperties(ifcopenshell.guid.new(), None, None, None, [e], lining)
            ids["doors"][f"{level}/{d['name']}"] = f"D{e.id()}"

        # EC08: a duct casing pinching the Level 2 corridor.
        if level == "Level 2":
            inside = CORRIDOR[1] - WALL / 2
            p = w.element("IfcBuildingElementProxy", "Duct casing", st,
                          w.solids(box(24.0, CORRIDOR[0] + WALL / 2, 24.6, inside - PINCH_FREE), z, CLEAR_H))
            ids["proxies"]["duct casing"] = p.GlobalId

    # Stairs: per core and storey, two flights of stepped blocks (horizontal treads, which 02a measures) and a
    # half-landing slab, aggregated under one IfcStair as Revit does.
    for core, c in CORES.items():
        x0, x1 = c["x"]
        r, t, n = STOREY_H / c["risers"], c["tread"], c["risers"] // 2
        run = (n - 1) * t
        y0 = CORRIDOR[1]
        for i in range(LEVELS.index(c["top"])):
            level, z = LEVELS[i], i * STOREY_H
            st = storeys[level]
            # No body of its own: 07 skips an IfcStair that has children and reads the flights and landing.
            stair = api.root.create_entity(f, ifc_class="IfcStair", name=f"Stair:core {core}:{level}")
            stair.PredefinedType = "HALF_TURN_STAIR"     # S6 needs a defined type, not NOTDEFINED
            w.place(stair)
            api.spatial.assign_container(f, relating_structure=st, products=[stair])
            up = [box(x0 + WALL / 2, y0 + k * t, x0 + 1.9, y0 + (k + 1) * t) for k in range(n - 1)]
            f1 = w.element("IfcStairFlight", f"Stair:core {core}:{level} Run 1", st,
                           [s for k, b in enumerate(up) for s in w.solids(b, z, (k + 1) * r)],
                           NumberOfRisers=n, NumberOfTreads=n - 1, RiserHeight=r, TreadLength=t)
            ly = y0 + run
            land = w.element("IfcSlab", f"Stair:core {core}:{level} Landing 1", st,
                             w.solids(box(x0 + WALL / 2, ly, x1 - WALL / 2, ly + LANDING_D), z + n * r - SLAB, SLAB),
                             PredefinedType="LANDING")
            down = [box(x0 + 2.1, ly - (k + 1) * t, x1 - WALL / 2, ly - k * t) for k in range(n - 1)]
            f2 = w.element("IfcStairFlight", f"Stair:core {core}:{level} Run 2", st,
                           [s for k, b in enumerate(down) for s in w.solids(b, z + n * r, (k + 1) * r)],
                           NumberOfRisers=n, NumberOfTreads=n - 1, RiserHeight=r, TreadLength=t)
            api.aggregate.assign_object(f, relating_object=stair, products=[f1, land, f2])
            ids["stairs"][f"core {core}/{level}"] = dict(stair=f"#{stair.id()}", runs=[f"#{f1.id()}", f"#{f2.id()}"])

    # EC11: the lift car, Levels 1-4 (L4 reads its body as W x D).
    top = LEVELS.index("Level 4") * STOREY_H + CLEAR_H
    lift = w.element("IfcTransportElement", "Lift car", storeys["Level 1"],
                     w.solids(box(CAR[0], CAR[2], CAR[1], CAR[3]), 0.0, top), PredefinedType="ELEVATOR")
    ids["lift"] = f"#{lift.id()}"

    # Paving outside each external door, so 02a can measure the step there (P4): flush at the front and the fire
    # escape, REAR_STOOP below the rear door.
    for name, shape, top_z in (("Paving front", box(13.0, -4.0, 23.0, 0.0 - WALL / 2), 0.0),
                               ("Paving rear", box(3.0, 14.0 + WALL / 2, 9.0, 18.0), -REAR_STOOP),
                               ("Paving east", box(CORE_A[1] + WALL / 2, 3.0, 40.0, 7.0), 0.0)):
        w.element("IfcSlab", name, storeys["Level 1"], w.solids(shape, top_z - SLAB, SLAB), PredefinedType="FLOOR")
    w.element("IfcSlab", "Roof", storeys["Level 5"],
              w.solids(box(CORE_B[1], 0.0, CORE_A[0], 14.0).buffer(WALL / 2, join_style=2), 4 * STOREY_H, SLAB),
              PredefinedType="ROOF")
    return f, ids


# ---------------------------------------------------------------- expected answers

def expected(ids):
    """{case, edge_cases: [{id, what, elements, expect}]}: what 02d and 11 should find, per class, from 00's limits."""
    classes = [c for c in json.loads(ROBOT_CLASSES.read_text())["classes"] if c["id"] != "probe"]
    lim = lambda c, f: next((v.get("limit") for g in c["features"].values() for k, v in g.items() if k == f), None)
    short = lambda c: c["id"].split(".")[1].upper()
    D, R = ids["doors"], ids["rooms"]

    def fails(f, value, below=True):
        """{class: pass|fail} for a value against each class's limit on feature f (below: fail when value < limit)."""
        out = {}
        for c in classes:
            L = lim(c, f)
            out[short(c)] = "n/a" if L is None else ("fail" if (value < L - 1e-9 if below else value > L + 1e-9) else "pass")
        return out

    cases = []
    for (level, flat_tag), clear in NARROW_DOORS.items():
        tag = f"{level[-1]}.{flat_tag}"
        cases.append(dict(id="EC01", what=f"{tag} bedroom door, clear {clear} m", feature="D1",
                          elements=[D[f"{level}/{tag} bedroom"]], expect=fails("D1", clear)))
    # The same doors, routed (11): a class that fails D1 at a bedroom door doesn't reach the bedroom, which has no
    # other door. Only Level 1 is asked of every class; Level 2's wheeled classes are stopped earlier by the stairs.
    for (level, flat_tag), clear in NARROW_DOORS.items():
        tag = f"{level[-1]}.{flat_tag}"
        e1 = fails("D1", clear)
        expect = {c: ("not reached" if v == "fail" else "reached") for c, v in e1.items()}
        if level != "Level 1":
            expect = {c: v for c, v in expect.items() if c not in ("C1", "C2", "C3")}
        cases.append(dict(id="EC01r", what=f"{tag} bedroom behind its {clear} m door", feature="route",
                          elements=[R[f"{level}/{tag} bedroom"]], expect=expect,
                          also="11 should judge the door by its clear width, not by the opening in the wall"))
    for t, th in THRESHOLDS.items():
        cases.append(dict(id="EC02", what=f"2.{t} front door threshold {th * 1000:.0f} mm", feature="P3",
                          elements=[D[f"Level 2/2.{t} front"]], expect=fails("P3", th, below=False)))
    cases.append(dict(id="EC03", what=f"rear entrance step {REAR_STOOP} m", feature="P4",
                      elements=[D["Level 1/rear entrance"]], expect=fails("P4", REAR_STOOP, below=False),
                      also="02a classes it an entrance; 11 lets in only the classes that pass"))
    # D3 as 02d judges it: the body's depth plus the margin, plus the leaf's swing for a class that opens the door
    # itself (door_access api or manual); a class that only passes open doors needs no room for the leaf.
    leaf = 1.0 + FRAME
    f15 = {short(c): "fail" if VESTIBULE_D < c["depth"] + 0.05 + (leaf if c["door_access"] in ("api", "manual") else 0) - 1e-9
           else "pass" for c in classes}
    cases.append(dict(id="EC04", what=f"main entrance flush; vestibule {VESTIBULE_D} m door to door", feature="P4, D3",
                      elements=[D["Level 1/main entrance"], D["Level 1/vestibule inner"], R["Level 1/vestibule"]],
                      expect=dict(P4=fails("P4", 0.0, below=False), D3=f15),
                      also="P2 also fails in the vestibule (too tight to turn): a side effect, not the case"))
    for core, c in CORES.items():
        r = STOREY_H / c["risers"]
        cases.append(dict(id="EC05", what=f"core {core} riser {r:.3f} m", feature="S1",
                          elements=[s["stair"] for k, s in ids["stairs"].items() if k.startswith(f"core {core}")],
                          # A class that doesn't climb isn't judged on risers (02d: n/a); 11 stops it at the stair.
                          expect={short(x): ("n/a" if not x["climbs_stairs"] else
                                             "pass" if r <= x["max_riser"] + 1e-9 else "fail") for x in classes}))
    cases.append(dict(id="EC06", what=f"3.N1 bedroom {SPLIT_STEP} m up", feature="P4",
                      elements=[D["Level 3/3.N1 bedroom"], D["Level 3/3.N1 bath"], R["Level 3/3.N1 bedroom"]],
                      expect=fails("P4", SPLIT_STEP, below=False),
                      also="both doors: the bath behind the raised bedroom is back on the main floor"))
    cases.append(dict(id="EC07", what="dead-end store 1.0 m wide", feature="P2",
                      elements=[R["Level 3/store passage"]], expect=fails("P2", STORE_W - WALL)))
    cases.append(dict(id="EC08", what=f"corridor free width {PINCH_FREE} m at the duct", feature="P1",
                      elements=[R["Level 2/corridor"]], expect=fails("P1", PINCH_FREE),
                      also="13: two robots, or a robot and a person (0.6 m), can't pass there"))
    cases.append(dict(id="EC09", what="4.S3 only through core A", feature="route",
                      elements=[R["Level 4/4.S3 living"], D["Level 4/4.S3 front (from core A)"]],
                      expect={short(c): ("reached" if c["climbs_stairs"] and STOREY_H / CORES["A"]["risers"] <= c["max_riser"] + 1e-9
                                         else "not reached") for c in classes},
                      also="13: closing core A cuts it off for every class"))
    cases.append(dict(id="EC10", what="Level 3 flats by either core", feature="route",
                      elements=[R["Level 3/3.N2 living"]],
                      expect={short(c): ("reached" if c["climbs_stairs"] else "not reached (no stairs, no lift link in 07)")
                              for c in classes},
                      also="13: closing either core still reaches them for C4; C5-C7 need core B"))
    cases.append(dict(id="EC11", what="lift Levels 1-4, door 0.80 m, car 1.1 x 1.5 m", feature="L1, L2, L4",
                      elements=[ids["lift"]] + [v for k, v in D.items() if "Elevator door" in k],
                      expect=dict(L1="lift found (02d has no fit rule for L1 yet)", L2=fails("L2", 0.80)),
                      also="known gap: 07-12 have no lift links, so no class reaches an upper floor by lift"))
    cases.append(dict(id="EC12", what="riser shafts with no door", feature="route",
                      elements=[v for k, v in R.items() if "riser shaft" in k], expect="not reached by any class"))
    cases.append(dict(id="EC13", what="cupboard door 0.50 m", feature="D1",
                      elements=[D["Level 1/1.N1 cupboard"]], expect=fails("D1", 0.50)))
    cases.append(dict(id="EC14", what="core A street door", feature="02a class",
                      elements=[D["Level 1/core A street"]], expect="fire escape"))
    cases.append(dict(id="EC15", what=f"headroom {HEADROOM_UNDER_LANDING} m under the half-landings", feature="P5",
                      elements=[v for k, v in R.items() if "/core " in k and not k.startswith("Level 5")],
                      expect=fails("P5", HEADROOM_UNDER_LANDING)))
    return dict(case=CASE, written=time.strftime("%Y-%m-%d"), classes_from=str(ROBOT_CLASSES.name),
                edge_cases=cases, ids=ids)


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="list the edge cases, write nothing")
    args = ap.parse_args()
    if args.dry_run:
        for k, v in EDGE_CASES.items():
            print(f"{k}  {v}")
        return
    if not ROBOT_CLASSES.exists():
        sys.exit(f"{ROBOT_CLASSES} not found: run 00-frameworks/robot/robot_classes.py first")
    f, ids = build()
    OUT.mkdir(parents=True, exist_ok=True)
    ifc = OUT / f"{CASE}.ifc"
    f.write(str(ifc))
    exp = expected(ids)                       # written after the IFC: it names the IFC's ids
    (OUT / "expected.json").write_text(json.dumps(exp, indent=1))
    counts = {k: len(f.by_type(k)) for k in ("IfcSpace", "IfcDoor", "IfcStair", "IfcStairFlight", "IfcSlab", "IfcWall")}
    print(f"{ifc}\n  {counts}\n  {len(exp['edge_cases'])} expected answers in expected.json")


if __name__ == "__main__":
    main()
