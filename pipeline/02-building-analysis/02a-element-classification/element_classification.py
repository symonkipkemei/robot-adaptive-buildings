"""Step 02a: classify the building's elements: doors, and stairs (stair_classification.py); lifts and ramps to follow.

Every door gets one class, the rule that decided it, and the rooms either side:

    not passable   a fixed leaf or a hatch under 1.8 m (01's "passable")
    entrance       one side in a room, the other outside the building, on the street side
    fire escape    one side in a room, the other outside, opening onto an outdoor slab that touches a
                   stair flight rising a full storey (a porch with its stair, a gallery); or the model
                   says Pset_DoorCommon.FireExit;
                   or the outside door of a stair core (a room 04 marked as a stair, or one a flight stands
                   in), its final exit, when the building has another entrance not from a stair core
    lift           a lift's landing door: a lift shaft (a room 04 recovered as a lift) on one side
    internal       a room on both sides
    cupboard       a room on one side; the other inside the building but in no room (a wardrobe)
    unresolved     no room on either side, and 05 joined it to none: it opens onto nothing inside, and
                   is never an entrance, whatever IsExternal says (Building A's D1018, 0.8 m up a wall)

How a door's sides are found: a point 0.7 m each way across the door, along its normal (the short
side of the door body's smallest rotated box, from the IFC; for a door with no body, a doorway or a
storefront panel, 01's normal from the hole or gap it fills), and the room under each. "Outside" is
more than 0.25 m beyond the building's outline: the storey's room footprints closed over the walls.
Where the points find fewer rooms than 05 joined (a thick wall, a small room, both in one room), 01's
rooms decide; where both land in no room, 01's rooms within reach decide internal or cupboard, and
the rule says so.

The model's own flags win where it sets them True (Pset_DoorCommon.IsExternal, FireExit). Building C
sets neither, and Revit writes IsExternal = False on every door type named "Interior", its front
doors included; each such contradiction is recorded on the door.

An entrance also gets its approach: a point 1 m outside it, level with its floor, where a robot
arrives. The ground outside Building C's entrances isn't modelled, so the threshold is assumed flush,
and each entrance says so.

The outdoor floor is read from the IFC, not from a graph, so this step runs before any navigation
graph: the part of an IfcSlab, level with the door's foot and within reach of its outside point, that
lies outside what the storey's rooms and walls enclose (walls too, so a hall with no room, like rank
22's stair hall, isn't outdoors). Names can't be used: Building C's porches and galleries are
"Floor:Generic - 8\" INT". An outdoor stair flight touching that floor at its foot or its head, and
rising a full storey, makes the door a fire escape. On Building C and Building K this gives the same classes as
the earlier rule on 05's probe graph (2026-11-13). Building K's D1002, D1005 and D1007 now say the
ground outside isn't modelled: no slab lies outside the first two, and D1005 opens into a walled
space with no room. Known gap: a front entrance on a podium reached by a
full-storey outdoor stair would be called a fire escape.

Every door also gets its orientation: which way it opens, as one vector per leaf (origin and direction, in world
coordinates), from IfcDoor.OperationType and the door's local axes. The angle from the closed leaf's line tells
the kind: a swing leaf 45° from its hinge, into the room it opens into; sliding and folding 0°, the way the leaf
goes; an opening 90° (its normal); a rolling shutter straight up. A leaf with no OperationType is "not recorded"
and gets none (Building A: 19 of 175). The convention (OPEN, LEFT, KINDS) was checked against Building A's Revit
plan.

Reads the IFC (for door normals, axes and flags, outdoor slabs and stair flights) and 01's spaces.json.
Writes <case>/elements.json to its folder in the outputs store (pipeline_outputs.outputs). Exits 2 when a case
has no entrance: it is classified and written, but steps 05 and 06, which start robots at an entrance, can't run on it.

    python element_classification.py [model.ifc ...]   # default: every IFC 04 wrote
"""

import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from shapely import MultiPoint
from shapely.errors import GEOSException
from shapely.geometry import Point, Polygon
from shapely.ops import unary_union
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))   # pipeline/: pipeline_outputs
from pipeline_outputs import outputs  # noqa: E402

HERE = Path(__file__).parent
FEATURES = HERE.parents[1]
DEFAULT_INPUTS = outputs("01-building-data/shared/data-healing")
SPACES = outputs("01-building-data/shared/data-assets")
OUTPUTS = outputs("02-building-analysis/02a-element-classification")

SIDE = 0.7               # m: how far each way across a door its two sides are sampled
OUTSIDE = 0.25           # m: a point this far beyond the building outline is outside
CLOSE = 0.6              # m: room footprints are closed over walls up to twice this thick
ROOM_LEVEL = 0.5         # m: a side point is in a room whose floor is within this of the door's foot
OUTDOOR_LEVEL = 0.3      # m: a slab whose top is within this of the door's foot is the floor it opens onto
OUTDOOR_REACH = 0.8      # m: and within this, in plan, of the door's outside point
MIN_FLOOR = 0.25         # m²: less than this outside the outline is a slab edge under the facade, not an outdoor floor
STAIR_REACH = 1.0        # m: an outdoor stair flight within this, in plan, of the outdoor floor touches it
WALL_PROBE = 1.0         # m: a wall standing at this height above a storey's floor encloses that storey
APPROACH = 1.0           # m: an entrance's approach point is this far outside it
FULL_STOREY = 2.0        # m: an outdoor stair rising this much reaches another storey: a fire escape
STEP_SEARCH = 1.0        # m: how far below an external door's foot the floor outside it is searched for: a step down
                         # to the pavement is measured (and judged, 02d's P4), not mistaken for ground not modelled
STREET = 0.02            # m: an outdoor floor more than this above the building's lowest one needs a way down to it
STAIR_IN_ROOM = 0.3      # share of a stair flight's plan a room must hold, at the room's level, to be a stair core

# A door's opening vectors use its local axes: u (local x) along the door, v (local y) across it. Checked against
# Building A's Revit plan, door by door (user, 2026-11-15, 02a_door_orientation_classification.ipynb):
OPEN = -1                # a swing leaf opens toward -v; with +1 every door swung the wrong way
LEFT = +1                # a ..._LEFT door's hinge is at the -u end, and SLIDING_TO_LEFT slides toward -u (not yet checked)

# IfcDoor.OperationType -> (kind, leaves, hand). DOUBLE_DOOR_SINGLE_SWING_OPPOSITE_* opens both leaves to the side
# opposite a single door's, not one leaf each way: Building A's storefront D1007 opens both into its vestibule.
KINDS = {
    "SINGLE_SWING_LEFT": ("swing", 1, "L"), "SINGLE_SWING_RIGHT": ("swing", 1, "R"),
    "SWING_FIXED_LEFT": ("swing", 1, "L"), "SWING_FIXED_RIGHT": ("swing", 1, "R"),
    "DOUBLE_SWING_LEFT": ("swing", 1, "L2"), "DOUBLE_SWING_RIGHT": ("swing", 1, "R2"),
    "DOUBLE_DOOR_SINGLE_SWING": ("swing", 2, "same"),
    "DOUBLE_DOOR_SINGLE_SWING_OPPOSITE_LEFT": ("swing", 2, "opposite"),
    "DOUBLE_DOOR_SINGLE_SWING_OPPOSITE_RIGHT": ("swing", 2, "opposite"),
    "DOUBLE_DOOR_DOUBLE_SWING": ("swing", 2, "both"),
    "SLIDING_TO_LEFT": ("sliding", 1, "L"), "SLIDING_TO_RIGHT": ("sliding", 1, "R"), "DOUBLE_DOOR_SLIDING": ("sliding", 2, None),
    "FOLDING_TO_LEFT": ("folding", 1, "L"), "FOLDING_TO_RIGHT": ("folding", 1, "R"), "DOUBLE_DOOR_FOLDING": ("folding", 2, None),
    "ROLLINGUP": ("rolling", 1, None), "REVOLVING": ("revolving", 1, None),
}
ANGLE = {"swing": 45, "sliding": 0, "folding": 0, "opening": 90, "rolling": 90}   # degrees from the closed leaf's line


def rings(footprint):
    return [footprint] if isinstance(footprint[0][0], (int, float)) else footprint


def outlines(rooms):
    """The building's outline per storey: room footprints closed over the walls between them, holes filled."""
    by_storey = {}
    for r in rooms:
        by_storey.setdefault(r["storey"], []).extend(Polygon([p[:2] for p in ring]) for ring in rings(r["footprint"]))
    out = {}
    for storey, polygons in by_storey.items():
        shape = unary_union(polygons).buffer(CLOSE, join_style="mitre").buffer(-CLOSE, join_style="mitre")
        out[storey] = unary_union([Polygon(p.exterior) for p in getattr(shape, "geoms", [shape])])
    return out


def enclosures(rooms, outline, walls):
    """Per storey, what the walls enclose, added to the room outline: closed over door gaps, holes filled.

    A space with no room (Building K's stair hall) is outside the room outline, so the stair inside it
    looked outdoors. Its walls still enclose it. Only the outdoor floor and stair tests use this;
    which side of a door is outside still comes from the room outline.
    """
    floors = {}
    for r in rooms:
        floors[r["storey"]] = min(floors.get(r["storey"], math.inf), r["z"])
    out = {}
    for storey, z in floors.items():
        standing = [footprint for footprint, lo, hi in walls if lo <= z + WALL_PROBE <= hi]
        shape = unary_union(standing).buffer(CLOSE, join_style="mitre").buffer(-CLOSE, join_style="mitre")
        filled = [Polygon(p.exterior) for p in getattr(shape, "geoms", [shape]) if not p.is_empty]
        out[storey] = unary_union(filled + [outline[storey]])
    return out


def ifc_facts(ifc_path, door_ids):
    """The IFC reads this step needs, in one pass.

    Returns ({door id: ((nx, ny), is_external, fire_exit, axes)}, slabs, flights, walls, ramps): axes as door_axes gives
    them; each slab, stair flight and wall as (plan footprint, lowest z, highest z), the footprint the convex hull
    of its vertices.

    Bodies come from ifcopenshell.geom.iterator, not create_shape: with IfcOpenShell 0.8.3 in WSL,
    create_shape returned vertices with garbage values (~1e-310) on every slab and stair flight of
    Building K and Building C, and two reads of one slab differed. One stray vertex at the origin turned
    a 1.5 m flight into a 12.5 m one. The iterator gave clean, repeatable bodies on both (2026-11-13).
    """
    import ifcopenshell
    import ifcopenshell.geom
    import ifcopenshell.util.element as element
    f = ifcopenshell.open(str(ifc_path))
    doors = [f.by_id(int(did[1:].split("-")[0])) for did in door_ids]     # D123, or D123-1: a curtain wall's door panel (01)
    xyz = mesh_vertices(f, doors + f.by_type("IfcSlab") + f.by_type("IfcStairFlight") + f.by_type("IfcWall")
                        + f.by_type("IfcRampFlight") + f.by_type("IfcRamp"))
    facts = {}
    for did, door in zip(door_ids, doors):
        common = element.get_pset(door, "Pset_DoorCommon") or {}
        facts[did] = (plan_normal(xyz.get(door.id())), common.get("IsExternal"), common.get("FireExit"),
                      door_axes(door, xyz.get(door.id())))

    def bodies(ifc_type):
        return [(MultiPoint(v[:, :2]).convex_hull, float(v[:, 2].min()), float(v[:, 2].max()))
                for e in f.by_type(ifc_type) if (v := xyz.get(e.id())) is not None and len(v) >= 3]

    return facts, bodies("IfcSlab"), bodies("IfcStairFlight"), bodies("IfcWall"), bodies("IfcRampFlight") + bodies("IfcRamp")


def mesh_vertices(f, elements):
    """{step id: world vertices (n, 3)} for the elements that mesh; an element with no body is left out."""
    import ifcopenshell.geom
    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    out = {}
    it = ifcopenshell.geom.iterator(settings, f, 1, include=elements)
    if it.initialize():
        while True:
            shape = it.get()
            v = np.array(shape.geometry.verts).reshape(-1, 3)
            out[shape.id] = v[np.isfinite(v).all(axis=1)]
            if not it.next():
                break
    return out


def plan_normal(xyz):
    """Unit normal (x, y) across a door body's smallest rotated box, or None when the body gives none.

    Non-finite coordinates are already dropped (mesh_vertices); a body with too little left, or none,
    has no normal: the door is then classed from 01's rooms instead.
    """
    if xyz is None or len(xyz) < 3:
        return None
    xy = xyz[:, :2]
    try:
        box = MultiPoint(xy).minimum_rotated_rectangle
        (x0, y0), (x1, y1), (x2, y2) = list(box.exterior.coords)[:3]
    except (GEOSException, ValueError, AttributeError):
        return None
    a, b = (x1 - x0, y1 - y0), (x2 - x1, y2 - y1)
    long = a if math.hypot(*a) >= math.hypot(*b) else b
    length = math.hypot(*long)
    return (-long[1] / length, long[0] / length) if length > 0 else None


def unit(a):
    a = np.asarray(a, float)
    n = np.linalg.norm(a)
    return a / n if n > 0 else a


def door_axes(door, xyz):
    """{operation, u, v, recovered, xy}: what a door's orientation needs from the IFC.

    operation is OperationType, the door's or else its type's; u and v its local x and y in plan; xy its body in plan.
    A curtain wall's door panel (01's D123-1) isn't an IfcDoor: no operation, and the wall's axes aren't the panel's.
    """
    import ifcopenshell.util.element as element
    import ifcopenshell.util.placement as placement
    if not door.is_a("IfcDoor"):
        return dict(operation="", u=None, v=None, recovered=False, xy=None)
    m = placement.get_local_placement(door.ObjectPlacement)
    return dict(operation=str(door.OperationType or getattr(element.get_type(door), "OperationType", None) or ""),
                u=unit(m[:2, 0]), v=unit(m[:2, 1]), recovered=bool(element.get_pset(door, "Pset_DoorRecovery")),
                xy=None if xyz is None or len(xyz) < 3 else xyz[:, :2])


def door_frame(d, axes):
    """(centre, u, v, half width) in plan, or None with no direction at all.

    The centre and half width come from the body's extent along u and v, not from the placement's origin, whose place
    in the door depends on the exporter. 01's recovered openings are placed unrotated (u = x, v = y) whatever their
    wall's direction (Building A's D1022 crosses a north-south wall), so they, and doors with no axes, take 01's normal.
    """
    u, v = axes["u"], axes["v"]
    if u is None or axes["recovered"]:
        if not d.get("normal"):
            return None
        v = unit(d["normal"])
        u = np.array([v[1], -v[0]])
    c, half = np.array([d["x"], d["y"]]), d["overall"] / 2
    if axes["xy"] is not None:
        a, b = (axes["xy"] - c) @ u, (axes["xy"] - c) @ v
        c = c + u * (a.min() + a.max()) / 2 + v * (b.min() + b.max()) / 2
        half = (a.max() - a.min()) / 2
    return c, u, v, half


def leaf_vectors(kind, leaves, hand, c, u, v, half):
    """[(origin (x, y), direction (x, y, z), length)], one per leaf (two for a leaf that swings both ways).

    swing: from the hinge at 45°, halfway between along the closed leaf (toward the latch) and across the door into
    the side it opens into. sliding, folding: along the wall, the way the leaf goes. opening: the normal. rolling: up.
    """
    s, left = OPEN * v, LEFT * u                      # the side a swing leaf opens into; hinge -> latch for a LEFT door
    if kind == "swing" and leaves == 1:
        a = left if hand.startswith("L") else -left
        return [(c - a * half, np.append(unit(a + side), 0), 2 * half) for side in ((s, -s) if hand.endswith("2") else (s,))]
    if kind == "swing":
        sides = {"same": (s,), "opposite": (-s,), "both": (s, -s)}[hand]
        return [(c - a * half, np.append(unit(a + side), 0), half) for a in (left, -left) for side in sides]
    if kind in ("sliding", "folding") and leaves == 1:
        return [(c, np.append(-left if hand == "L" else left, 0), 2 * half)]
    if kind in ("sliding", "folding"):
        return [(c - u * half / 2, np.append(-u, 0), half), (c + u * half / 2, np.append(u, 0), half)]
    if kind == "opening":
        return [(c, np.append(v, 0), 2 * half)]
    if kind == "rolling":
        return [(c, np.array([0.0, 0.0, 1.0]), 2 * half)]
    return []


def orientation(d, axes, side):
    """{kind, operation, angle, opens_into, vectors}: which way the door opens. side(p) -> room id, "outside" or None.

    kind: swing, sliding, folding, opening, rolling, revolving; "not recorded" for a leaf with no OperationType;
    "not passable" for 01's fixed leaves and low holes. Each vector: origin [x, y, z] (z the door's foot), dir (a unit
    vector), and leaf (its length), or width for an opening. opens_into: the room a swing leaf opens into, "outside",
    "both" for one that swings both ways, or None.
    """
    if not d["passable"] or axes is None:
        return dict(kind="not passable", operation=d["operation"] or None, angle=None, opens_into=None, vectors=[])
    kind, leaves, hand = KINDS.get(axes["operation"], (None, 1, None))
    kind = kind or ("opening" if d.get("opening") else "not recorded")
    frame = door_frame(d, axes)
    vectors = leaf_vectors(kind, leaves, hand, *frame) if frame else []
    opens_into = None
    if kind == "swing" and vectors:
        c, _, v, _ = frame
        sides = {side(c + SIDE * np.sign(dv[:2] @ v) * v) for _, dv, _ in vectors}
        opens_into = sides.pop() if len(sides) == 1 else "both"
    length = "width" if kind == "opening" else "leaf"
    return dict(kind=kind, operation=axes["operation"] or None, angle=ANGLE.get(kind) if vectors else None,
                opens_into=opens_into,
                vectors=[{"origin": [round(float(o[0]), 3), round(float(o[1]), 3), round(d["z"], 3)],
                          "dir": [round(float(x), 3) for x in dv], length: round(float(n), 3)} for o, dv, n in vectors])


def outdoors(footprint, shape):
    """The part of a footprint more than OUTSIDE beyond the storey's enclosure (all of it with none)."""
    return footprint if shape is None else footprint.difference(shape.buffer(OUTSIDE))


def outdoor_floor(slabs, outside_point, z, shape):
    """The outdoor floor a door opens onto: the parts of slabs level with its foot that lie outside the outline,
    within reach of its outside point. A slab can run under the facade (Building K's ground floor), so only its
    outdoor part counts, as the outdoor floor nodes did in the graph rule this replaces."""
    parts = [(outdoors(s[0], shape), s[1], s[2]) for s in slabs if abs(s[2] - z) < OUTDOOR_LEVEL]
    return [p for p in parts if p[0].area >= MIN_FLOOR and p[0].distance(outside_point) < OUTDOOR_REACH]


def ground_at(slabs, approach, z, shape):
    """(top z, outdoor part) of the floor outside an external door, at its approach point: the outdoor parts of slabs
    from STEP_SEARCH below the door's foot to OUTDOOR_LEVEL above it, within reach of the approach point; the one under
    the point, else the nearest, and of those the one closest in height to the door. None if none is modelled."""
    parts = [(outdoors(s[0], shape), s[2]) for s in slabs if z - STEP_SEARCH <= s[2] <= z + OUTDOOR_LEVEL]
    parts = [(p, top) for p, top in parts if p.area >= MIN_FLOOR and p.distance(approach) < OUTDOOR_REACH]
    if not parts:
        return None
    p, top = min(parts, key=lambda t: (round(t[0].distance(approach), 1), abs(t[1] - z)))
    return top, p


def way_down(part, top, flights, ramps, shape):
    """What leads down from an outdoor floor: "stair" or "ramp" if one is modelled outside the building with its head
    level with the floor, within reach of it; else None."""
    for kind, bodies in (("stair", flights), ("ramp", ramps)):
        for footprint, lo, hi in bodies:
            out = outdoors(footprint, shape)
            if out.area >= MIN_FLOOR and abs(hi - top) < OUTDOOR_LEVEL and out.distance(part) < STAIR_REACH and hi - lo > STREET:
                return kind
    return None


def stair_rise(floor, flights, shape):
    """The largest rise of an outdoor stair flight whose foot or head is level with this floor and within reach of it."""
    rises = [hi - lo for footprint, lo, hi in flights if outdoors(footprint, shape).area >= MIN_FLOOR
             for part, _, top in floor
             if min(abs(lo - top), abs(hi - top)) < OUTDOOR_LEVEL and outdoors(footprint, shape).distance(part) < STAIR_REACH]
    return max(rises, default=0.0)


def classify_doors(ifc_path, spaces):
    """One entry per door in spaces.json, with its class, the rule that decided it, and its sides."""
    rooms = spaces["rooms"]
    shapes = [unary_union([Polygon([p[:2] for p in ring]) for ring in rings(r["footprint"])]) for r in rooms]
    outline = outlines(rooms)
    # Not-passable doors are classed by 01's flag alone; some (a ceiling hatch) have no usable body to take a normal from.
    facts, slabs, flights, walls, ramps = ifc_facts(ifc_path, [d["id"] for d in spaces["doors"] if d["passable"]])
    enclosure = enclosures(rooms, outline, walls)
    lifts = {r["id"] for r in rooms if r.get("lift")}

    def room_at(p, z):
        hits = [r for r, s in zip(rooms, shapes) if abs(r["z"] - z) < ROOM_LEVEL and s.covers(p)]
        return min(hits, key=lambda r: r["area"])["id"] if hits else None

    doors = []
    for d in spaces["doors"]:
        entry = dict(id=d["id"], name=d["name"], storey=d["storey"], x=d["x"], y=d["y"], z=d["z"], clear=d["clear"])
        if not d["passable"]:
            doors.append(entry | dict(cls="not passable", rule=f"{d['operation'] or 'no operation'}, or under 1.8 m tall",
                                      rooms=d["rooms"]))
            continue
        normal, is_external, fire_exit, _ = facts[d["id"]]
        # A doorway or a storefront panel has no body to take a normal from; 05 gives one from the hole or gap it
        # fills. Without it both sides went unsampled, and Building A's main entrance panel read as a cupboard.
        normal = normal or (tuple(d["normal"]) if d.get("normal") else None)
        centre, z, shape = (d["x"], d["y"]), d["z"], outline.get(d["storey"])
        nx_, ny_ = normal or (0.0, 0.0)               # no normal: both sample points sit on the door, in no room
        sides = [Point(centre[0] + s * SIDE * nx_, centre[1] + s * SIDE * ny_) for s in (1, -1)]
        side_rooms = [room_at(p, z) for p in sides] if normal else [None, None]
        outside = [r is None and shape is not None and shape.distance(p) > OUTSIDE for p, r in zip(sides, side_rooms)]
        entry |= dict(rooms=[r for r in side_rooms if r], model_flags=dict(IsExternal=is_external, FireExit=fire_exit))
        if not any(side_rooms) and not d["rooms"]:
            # It opens onto nothing inside: never an entrance, whatever the model's IsExternal says (Building A's
            # D1018 stands 0.8 m up a stair core's wall). Left for a person to look at.
            doors.append(entry | dict(cls="unresolved", rule="no room on either side, and none within reach (01): opens onto nothing inside"))
            continue
        if lifts & set(side_rooms + d["rooms"]):
            doors.append(entry | dict(cls="lift", rule="a lift's landing door: a lift shaft on one side (01)",
                                      rooms=sorted(set(filter(None, side_rooms)) | set(d["rooms"]))))
            continue
        if not (is_external or (any(outside) and any(side_rooms))):
            if len(set(filter(None, side_rooms))) < 2 and len(set(d["rooms"])) >= 2:
                # 05 joined two rooms (across a thick wall, or down steps) where the samples 0.7 m out found fewer: a
                # small room, a thick wall, or both samples in one room. 01's join, made for exactly this, wins.
                doors.append(entry | dict(cls="internal", rule="rooms 05 joined; its sides sampled fewer", rooms=d["rooms"]))
            elif all(side_rooms) and side_rooms[0] != side_rooms[1]:
                doors.append(entry | dict(cls="internal", rule="a room on both sides"))
            elif any(side_rooms):
                doors.append(entry | dict(cls="cupboard", rule="a room on one side; the other inside the building, in no room",
                                          rooms=sorted(set(filter(None, side_rooms)))))
            elif len(d["rooms"]) >= 2:
                # Sampling missed both sides (small rooms, or a door body too square for a clear normal):
                # 05 found the rooms within 0.3 m of the door, which is enough to call it internal.
                doors.append(entry | dict(cls="internal", rule="rooms within 0.3 m of the door (01); its sides sampled none",
                                          rooms=d["rooms"]))
            elif d["rooms"]:
                doors.append(entry | dict(cls="cupboard", rule="one room within 0.3 m of the door (01); its sides sampled none",
                                          rooms=d["rooms"]))
            else:
                doors.append(entry | dict(cls="unresolved", rule="no room on either side, and none within 0.3 m"))
            continue

        # External: which side is outside, and what the outdoor floor there reaches.
        k = outside.index(True) if any(outside) else 1
        sign = 1 if k == 0 else -1
        walled = enclosure.get(d["storey"])
        near = outdoor_floor(slabs, sides[k], z, walled)
        rise = stair_rise(near, flights, walled)
        conflicts = ["model says IsExternal = False"] if is_external is False else []
        if fire_exit:
            cls, rule = "fire escape", "Pset_DoorCommon.FireExit"
        elif rise >= FULL_STOREY:
            cls, rule = "fire escape", f"opens onto an outdoor slab touching a stair flight that rises {rise:.1f} m"
        else:
            cls, rule = "entrance", "opens onto the street side" + ("" if near else " (ground not modelled)")
        if cls == "fire escape" and fire_exit is False:
            conflicts.append("model says FireExit = False")
        approach = [round(centre[0] + sign * APPROACH * nx_, 3), round(centre[1] + sign * APPROACH * ny_, 3), z]
        ground = ground_at(slabs, Point(approach[:2]), z, walled)
        doors.append(entry | dict(cls=cls, rule=rule, room=side_rooms[1 - k] or side_rooms[k] or d["rooms"][0], outdoor_floor_modelled=bool(near),
                                  approach=approach,
                                  ground_z=round(ground[0], 3) if ground else None,
                                  step=round(z - ground[0], 3) if ground else None,
                                  way_down=way_down(ground[1], ground[0], flights, ramps, walled) if ground else None,
                                  threshold=f"step {z - ground[0]:.2f} m to the floor outside" if ground else "not measured (ground not modelled)",
                                  model_conflicts=conflicts))

    def side(p, z, shape):
        room = room_at(Point(p), z)
        return room or ("outside" if shape is not None and shape.distance(Point(p)) > OUTSIDE else None)

    # The street: the building's lowest outdoor floor at an external door. One above it needs a way down, which an
    # entrance's step at the door doesn't show (Building A's D1011: flush with its stoop, 0.38 m above the pavement).
    street = min((e["ground_z"] for e in doors if e.get("ground_z") is not None), default=None)
    for e in doors:
        if e.get("ground_z") is not None:
            e["street_drop"] = round(e["ground_z"] - street, 3)
            if e["street_drop"] <= STREET:
                e["way_down"] = None

    source = {d["id"]: d for d in spaces["doors"]}
    for entry in doors:
        d = source[entry["id"]]
        axes = facts[d["id"]][3] if d["id"] in facts else None
        entry["orientation"] = orientation(d, axes, lambda p, d=d: side(p, d["z"], outline.get(d["storey"])))
    return final_exits(doors, rooms, shapes, flights)


def classify_stairs(ifc_path):
    """Every stair, from its geometry, tread by tread (stair_classification.py): runs, landings, turns, type."""
    import ifcopenshell
    from stair_classification import classify
    return classify(ifcopenshell.open(str(ifc_path)))


def final_exits(doors, rooms, shapes, flights):
    """An entrance from a stair core is the stair's final exit, a fire escape, when the building has another entrance
    that isn't from one (user, 2026-11-14: Building A's D1002, the outside door at the foot of its east stair). A
    stair core is a room 04 marked as a stair, or one a stair flight stands in. Without another entrance it stays an
    entrance: a walk-up's front door often opens into the stair hall (Building C's two do).
    The other entrance must lead to the stair core through the building's doors: since 2026-12-13, an entrance into a
    room with no way on (18287's storerooms, garage and shop: 10 such doors) doesn't make the stair hall's own outside
    door a fire escape, which had left the flats with no way in from the street."""
    core = {r["id"] for r in rooms if r.get("stair")}
    core |= {r["id"] for r, shape in zip(rooms, shapes)
             for footprint, lo, hi in flights if lo < r["z"] + ROOM_LEVEL and hi > r["z"]
             and footprint.intersection(shape).area >= STAIR_IN_ROOM * footprint.area}
    from_core = [d for d in doors if d["cls"] == "entrance" and d.get("room") in core]
    others = [d for d in doors if d["cls"] == "entrance" and d.get("room") not in core and d.get("room")]
    # Rooms joined through doors with a room on each side. Flights between storeys aren't followed: a core is reached
    # on its own storey, as the entrances are.
    links = defaultdict(set)
    for d in doors:
        rs = [r for r in d.get("rooms") or [] if r]
        for a in rs:
            links[a] |= set(rs) - {a}
    seen, todo = set(), [d["room"] for d in others]
    while todo:
        r = todo.pop()
        if r not in seen:
            seen.add(r)
            todo.extend(links[r] - seen)
    from_core = [d for d in from_core if d["room"] in seen]
    if not from_core:
        return doors
    for d in from_core:
        d.update(cls="fire escape", rule=f"the final exit of a stair core ({d['room']} holds a stair); the building has "
                                         "other entrances")
        if d["model_flags"].get("FireExit") is False:
            d["model_conflicts"].append("model says FireExit = False")
    return doors


def run(ifc_path, out=OUTPUTS):
    """Classifies one case's elements; writes and returns elements.json."""
    case = ifc_path.stem
    spaces = json.load(open(SPACES / case / "spatial" / "spaces.json"))
    doors = classify_doors(ifc_path, spaces)
    stairs = classify_stairs(ifc_path)
    result = dict(case=case, ifc=ifc_path.name, doors=doors, stairs=stairs, stair_types=dict(Counter(s["type"] for s in stairs)),
                  door_classes=dict(Counter(d["cls"] for d in doors)),
                  door_orientations=dict(Counter(d["orientation"]["kind"] for d in doors)),
                  entrance_rooms=sorted({d["room"] for d in doors if d["cls"] == "entrance" and d["room"]}),
                  # An entrance into a space with no room (Building K: 4 of 6, e.g. a stair hall 04 leaves without one).
                  # 11 still links it, to the unlabelled points just inside.
                  entrances_without_room=[d["id"] for d in doors if d["cls"] == "entrance" and not d["room"]])
    (out / case).mkdir(parents=True, exist_ok=True)
    json.dump(result, open(out / case / "elements.json", "w"), indent=1)
    return result


if __name__ == "__main__":
    paths = [Path(p) for p in sys.argv[1:]] or sorted(DEFAULT_INPUTS.glob("*.ifc"))
    if not paths:
        sys.exit(f"No IFC in {DEFAULT_INPUTS}: run 04 heal_data.py first, or name the IFC.")
    without_entrance = []
    for path in paths:
        for need, step in ((path, "the IFC"), (SPACES / path.stem / "spatial" / "spaces.json", "05 export_assets.py")):
            if not Path(need).exists():
                sys.exit(f"No {need}: run {step} on {path.stem} first.")
        result = run(path)
        print(f"{result['case']}: {result['door_classes']}\n  orientations: {result['door_orientations']}\n  stairs: {result['stair_types']}")
        for d in result["doors"]:
            if d["cls"] in ("entrance", "fire escape"):
                print(f"  {d['id']:8s} {d['storey']:8s} room {d['room'] or '-':4s} {d['cls']:11s} {d['rule']}"
                      + (f"  [{'; '.join(d['model_conflicts'])}]" if d["model_conflicts"] else ""))
        if not result["entrance_rooms"]:
            without_entrance.append(result["case"])
            print("  no entrance found: no external door opens onto the street side", file=sys.stderr)
            continue
        print(f"  entrance rooms: {', '.join(result['entrance_rooms'])} -> {OUTPUTS / result['case']}")
        if result["entrances_without_room"]:
            print(f"  entrances into no room: {', '.join(result['entrances_without_room'])}")
    # Exit 2, not 1: every case is classified and written, but these have no entrance, so the steps that
    # start robots at one (05, 06) can't run on them. The building steps (02b-02d) still can.
    if without_entrance:
        print(f"No entrance found in {len(without_entrance)} case(s): {', '.join(without_entrance)}. Set "
              "Pset_DoorCommon.IsExternal (and FireExit) on the entrance doors in the model and re-export.", file=sys.stderr)
        sys.exit(2)
