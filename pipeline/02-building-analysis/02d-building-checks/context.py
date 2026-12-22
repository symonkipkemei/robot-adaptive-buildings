"""What every check reads, for one case, each read once and cached (a rule context and a model cache).

Sources: the healed IFC (01), rooms and doors (01), elements, rooms and zones (06a-06c), the robot
classes (00) and the features catalogue (O2). No navigation graph: a building check judges the
building alone, and the network (step 11) decides which results a route meets.

A scope limits what the checks judge, never what they look up:
    building      every room, door and element
    circulation   the circulation rooms (02b's circulation shape, or 02c's common rooms), the doors with
                  a side in one (and every lift door), and the elements whose body overlaps one.
Stairs, flights, lifts, slabs, walls, and looking a room up (by id, at a point, the storey outlines and
enclosures) stay whole-building in every scope: a stair is circulation, and a floor that continues
beyond a corridor is still a floor.
"""

import json
import re
from functools import cached_property
from pathlib import Path

from shapely.geometry import Polygon
from shapely.ops import unary_union

from utils import geometry as g
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))   # pipeline/: pipeline_outputs
from pipeline_outputs import outputs  # noqa: E402

HERE = Path(__file__).parent
FEATURES = HERE.parents[1]
IFCS = outputs("01-building-data/shared/data-healing")
SPACES = outputs("01-building-data/shared/data-assets")
ANALYSIS = FEATURES / "02-building-analysis"
CLASSES = outputs("00-frameworks/robot") / "robot-classes.json"
CATALOGUE = FEATURES / "00-frameworks" / "building" / "building-features-catalogue.json"

ON_FLOOR = 0.3          # m: an element whose bottom is within this of a room's floor stands on it (an obstacle)
CLOSE = 0.6             # m: footprints are closed over walls up to twice this thick (as 02a)
WALL_PROBE = 1.0        # m: a wall standing at this height above a storey's floor encloses it (as 02a)
GENERIC_ROOM = re.compile(r"(\d+\s*)?(room|recovered)(\s*\d+)?", re.I)   # step 01's rooms and 01's recovered ones
LIFT_DOOR = re.compile(r"elev|lift", re.I)
SCOPES = ("building", "circulation")
STOREY_REACH = 3.0      # m: an element whose body is within this above a room's floor (and not below it) is on that floor
# Read the same in every scope, so a scoped context takes them from the whole-building one instead of re-reading.
SHARED = ("spaces", "inventory", "elements", "room_shapes", "zones", "_classes", "catalogue", "ifc", "scale", "_meshes",
          "storeys", "all_rooms", "room", "corridors", "names_generic", "all_doors", "flights", "stairs", "outlines",
          "walls", "enclosures", "slabs", "lifts")


def rings(footprint):
    return [footprint] if isinstance(footprint[0][0], (int, float)) else footprint


class Context:
    def __init__(self, case, ifc_path=None, scope="building"):
        if scope not in SCOPES:
            raise ValueError(f"unknown scope {scope!r}: one of {SCOPES}")
        self.case = case
        self.ifc_path = Path(ifc_path or IFCS / f"{case}.ifc")
        self.scope = scope

    def scoped(self, scope):
        """The same building in another scope, sharing everything already read or meshed."""
        other = Context(self.case, self.ifc_path, scope)
        other.__dict__.update({k: v for k, v in self.__dict__.items() if k in SHARED})
        return other

    # ---------------- inputs

    @cached_property
    def spaces(self):
        return json.load(open(SPACES / self.case / "spatial" / "spaces.json"))

    @cached_property
    def inventory(self):
        return json.load(open(SPACES / self.case / "spatial" / "inventory.json"))

    def _analysis(self, part, name):
        path = outputs("02-building-analysis/" + part) / self.case / name
        return json.load(open(path)) if path.exists() else None

    @cached_property
    def elements(self):
        return self._analysis("02a-element-classification", "elements.json")

    @cached_property
    def room_shapes(self):
        return self._analysis("02b-room-classification", "rooms.json")

    @cached_property
    def zones(self):
        return self._analysis("02c-zone-classification", "zones.json")

    @cached_property
    def _classes(self):
        return json.load(open(CLASSES))

    @cached_property
    def robots(self):
        """The robot classes the checks judge fit for (the probe is not a robot)."""
        return {c["id"]: c for c in self._classes["classes"] if c["id"] != "probe"}

    @property
    def margin(self):
        return self._classes["margin"]

    @cached_property
    def catalogue(self):
        return {f["id"]: f for f in json.load(open(CATALOGUE))["features"]}

    @cached_property
    def ifc(self):
        import ifcopenshell
        return ifcopenshell.open(str(self.ifc_path))

    @cached_property
    def scale(self):
        import ifcopenshell.util.unit as unit
        return unit.calculate_unit_scale(self.ifc)

    def by_type(self, *types):
        out = []
        for t in types:
            try:
                out += self.ifc.by_type(t)
            except RuntimeError:            # the type isn't in this schema
                pass
        return out

    @cached_property
    def _meshes(self):
        """Every body the checks look at, meshed in one iterator pass."""
        wanted = self.by_type("IfcDoor", "IfcWindow", "IfcSlab", "IfcStairFlight", "IfcStair", "IfcRamp", "IfcRampFlight",
                              "IfcWall", "IfcRailing", "IfcBeam", "IfcMember", "IfcCovering", "IfcFurnishingElement",
                              "IfcTransportElement", "IfcFlowSegment", "IfcFlowFitting", "IfcFlowTerminal",
                              "IfcCurtainWall", "IfcPlate")
        return g.meshes(self.ifc, {e.id(): e for e in wanted}.values())

    def mesh(self, element):
        return self._meshes.get(element.id())

    def all_bodies(self, *types):
        """[(entity, vertices, faces)] for the elements of these types that mesh, in every scope."""
        return [(e, *m) for e in self.by_type(*types) if (m := self.mesh(e))]

    def bodies(self, *types):
        """all_bodies, limited to the scope: in circulation, the bodies that overlap a circulation room."""
        out = self.all_bodies(*types)
        return out if self.scope == "building" else [b for b in out if self.in_scope(g.hull(b[1]), float(b[1][:, 2].min()), float(b[1][:, 2].max()))]

    def in_scope(self, plan, zmin, zmax):
        """Whether something with this plan shape and height range is in the scope's rooms."""
        if self.scope == "building":
            return True
        tree, rooms = self._scope_tree
        return any(zmax >= rooms[i]["z"] - 0.1 and zmin <= rooms[i]["z"] + STOREY_REACH and rooms[i]["poly"].intersects(plan)
                   for i in tree.query(plan))

    @cached_property
    def _scope_tree(self):
        from shapely import STRtree
        return STRtree([r["poly"] for r in self.corridors]), self.corridors

    # ---------------- the building, interpreted

    @cached_property
    def storeys(self):
        return {s["name"]: s["elevation_m"] for s in self.inventory["storeys"]}

    @cached_property
    def rooms(self):
        """The rooms the checks judge: every room, or in circulation the circulation rooms."""
        return self.all_rooms if self.scope == "building" else self.corridors

    @cached_property
    def all_rooms(self):
        """01's rooms with their plan polygon, 02b's shape and 02c's zone, in every scope."""
        shape = {r["id"]: r["shape"] for r in (self.room_shapes or {}).get("rooms", [])}
        zone = {rid: z["id"] for z in (self.zones or {}).get("zones", []) for rid in z["rooms"]}
        common = set((self.zones or {}).get("common", []))
        out = []
        for r in self.spaces["rooms"]:
            poly = unary_union([Polygon([p[:2] for p in ring]) for ring in rings(r["footprint"])]).buffer(0)
            out.append(dict(id=r["id"], name=r["name"], storey=r["storey"], z=r["z"], area=r["area"], poly=poly,
                            shape=shape.get(r["id"]), zone=zone.get(r["id"]), common=r["id"] in common))
        return out

    @cached_property
    def room(self):
        return {r["id"]: r for r in self.all_rooms}

    @cached_property
    def corridors(self):
        """Circulation rooms: 02b's circulation shape, or a common room in 02c."""
        return [r for r in self.all_rooms if r["shape"] == "circulation" or r["common"]]

    @cached_property
    def names_generic(self):
        return all(GENERIC_ROOM.fullmatch((r["name"] or "").strip()) for r in self.all_rooms)

    @cached_property
    def furniture(self):
        out = []
        for e, v, f in self.bodies("IfcFurnishingElement"):
            out.append(dict(id=f"#{e.id()}", name=e.Name or "", hull=g.hull(v), zmin=float(v[:, 2].min()), zmax=float(v[:, 2].max())))
        return out

    def free(self, room):
        """A room's floor less the furniture standing on it."""
        z = room["z"]
        standing = [f["hull"] for f in self.furniture if f["zmin"] < z + ON_FLOOR and f["zmax"] > z + 0.1
                    and f["hull"].intersects(room["poly"])]
        return room["poly"].difference(unary_union(standing)) if standing else room["poly"]

    def room_at(self, point, z):
        hits = [r for r in self.all_rooms if abs(r["z"] - z) < 0.5 and r["poly"].covers(point)]
        return min(hits, key=lambda r: r["area"]) if hits else None

    @cached_property
    def doors(self):
        """The doors the checks judge: every door, or in circulation those with a side in a circulation room,
        and every lift door."""
        if self.scope == "building":
            return self.all_doors
        ids = {r["id"] for r in self.corridors}
        return [d for d in self.all_doors if d["lift"] or ids & set(d["rooms"])]

    @cached_property
    def all_doors(self):
        """01's doors, with 02a's class and the IFC's own facts: height, operation, flags, tag, threshold, normal."""
        import ifcopenshell.util.element as ue
        cls = {d["id"]: d for d in (self.elements or {}).get("doors", [])}
        out = []
        for d in self.spaces["doors"]:
            e = self.ifc.by_id(int(d["id"][1:].split("-")[0]))     # D123, or D123-1: a curtain wall's door panel (01)
            common = ue.get_pset(e, "Pset_DoorCommon") or {}
            op = getattr(e, "OperationType", None) or getattr(ue.get_type(e), "OperationType", None) or d["operation"]
            m = self.mesh(e)
            out.append(d | dict(cls=cls.get(d["id"], {}).get("cls"), info=cls.get(d["id"], {}),
                                height=float(e.OverallHeight) * self.scale if getattr(e, "OverallHeight", None) else None,
                                operation=str(op or "NOTDEFINED"), fire_rating=common.get("FireRating"),
                                has_drive=common.get("HasDrive"), tag=(getattr(e, "Tag", None) or "").strip(),
                                threshold=self._threshold(e), normal=g.plan_normal(m[0]) if m else None,
                                lift=bool(LIFT_DOOR.search(d["name"] or ""))))
        return out

    def _threshold(self, door):
        """IfcDoorLiningProperties.ThresholdThickness on the door or its type, in m, or None."""
        import ifcopenshell.util.element as ue
        holders = [door] + ([t] if (t := ue.get_type(door)) else [])
        for h in holders:
            sets = list(getattr(h, "HasPropertySets", None) or []) + \
                   [r.RelatingPropertyDefinition for r in getattr(h, "IsDefinedBy", None) or [] if r.is_a("IfcRelDefinesByProperties")]
            for s in sets:
                if s.is_a("IfcDoorLiningProperties") and s.ThresholdThickness is not None:
                    return float(s.ThresholdThickness) * self.scale
        return None

    def door_sides(self, door):
        """[(sign, room or None)] for both sides of a door, from its normal; [] without a normal."""
        if not door["normal"]:
            return []
        c = (door["x"], door["y"])
        return [(s, self.room_at(g.side_point(c, door["normal"], s), door["z"])) for s in (1, -1)]

    @cached_property
    def flights(self):
        import ifcopenshell.util.element as ue
        out = []
        for e, v, f in self.all_bodies("IfcStairFlight"):
            p = ue.get_pset(e, "Pset_StairFlightCommon") or {}
            riser = getattr(e, "RiserHeight", None) or p.get("RiserHeight")
            tread = getattr(e, "TreadLength", None) or p.get("TreadLength")
            n = getattr(e, "NumberOfRisers", None) or p.get("NumberOfRiser") or p.get("NumberOfRisers")
            parent = ue.get_aggregate(e)
            zmin, zmax = float(v[:, 2].min()), float(v[:, 2].max())
            if riser is None and n:
                riser = (zmax - zmin) / int(n) / self.scale
            out.append(dict(id=f"#{e.id()}", name=e.Name or "", storey=self._storey_of(zmin),
                            riser=float(riser) * self.scale if riser else None, tread=float(tread) * self.scale if tread else None,
                            nosing=p.get("NosingLength"), type=str(getattr(e, "PredefinedType", "") or ""),
                            stair=parent, footprint=g.footprint(v, f), zmin=zmin, zmax=zmax))
        return out

    @cached_property
    def stairs(self):
        import ifcopenshell.util.element as ue
        out = []
        for e in self.by_type("IfcStair"):
            kind = str(e.PredefinedType or ue.get_predefined_type(e) or "NOTDEFINED")
            flights = [f for f in self.flights if f["stair"] is not None and f["stair"].id() == e.id()]
            zs = [f["zmin"] for f in flights] + [f["zmax"] for f in flights]
            out.append(dict(id=f"#{e.id()}", name=e.Name or "", type=kind, flights=flights,
                            rise=max(zs) - min(zs) if zs else None, storey=self._storey_of(min(zs)) if zs else None))
        return out

    def _storey_of(self, z):
        below = [(e, n) for n, e in self.storeys.items() if e <= z + 0.3]
        return max(below)[1] if below else None

    @cached_property
    def outlines(self):
        """Per storey: room footprints closed over the walls between them, holes filled (as 02a)."""
        by = {}
        for r in self.all_rooms:
            by.setdefault(r["storey"], []).append(r["poly"])
        out = {}
        for s, polys in by.items():
            shape = unary_union(polys).buffer(CLOSE, join_style="mitre").buffer(-CLOSE, join_style="mitre")
            out[s] = unary_union([Polygon(p.exterior) for p in getattr(shape, "geoms", [shape]) if not p.is_empty])
        return out

    @cached_property
    def walls(self):
        return [(g.hull(v), float(v[:, 2].min()), float(v[:, 2].max())) for _, v, _ in self.all_bodies("IfcWall")]

    @cached_property
    def enclosures(self):
        """Per storey, what its rooms and walls enclose (as 02a): a hall with no room is still indoors."""
        floors = {}
        for r in self.all_rooms:
            floors[r["storey"]] = min(floors.get(r["storey"], 1e9), r["z"])
        out = {}
        for s, z in floors.items():
            standing = [fp for fp, lo, hi in self.walls if lo <= z + WALL_PROBE <= hi]
            shape = unary_union(standing).buffer(CLOSE, join_style="mitre").buffer(-CLOSE, join_style="mitre")
            out[s] = unary_union([Polygon(p.exterior) for p in getattr(shape, "geoms", [shape]) if not p.is_empty]
                                 + [self.outlines[s]])
        return out

    @cached_property
    def slabs(self):
        """Every slab; `roof` when it is a roof (its type, its name, or part of an IfcRoof), which no one walks on."""
        import ifcopenshell.util.element as ue
        out = []
        for e, v, f in self.all_bodies("IfcSlab"):
            kind = str(getattr(e, "PredefinedType", "") or "")
            parent = ue.get_aggregate(e)
            roof = kind == "ROOF" or bool(re.search(r"roof", e.Name or "", re.I)) or bool(parent and parent.is_a("IfcRoof"))
            out.append(dict(id=f"#{e.id()}", name=e.Name or "", type=kind, roof=roof, footprint=g.footprint(v, f),
                            top=float(v[:, 2].max()), bottom=float(v[:, 2].min())))
        return out

    @cached_property
    def lift_doors(self):
        return [d for d in self.doors if d["lift"]]

    @cached_property
    def lifts(self):
        return [e for e in self.by_type("IfcTransportElement")
                if "ELEVATOR" in str(getattr(e, "PredefinedType", "") or "").upper() or LIFT_DOOR.search(e.Name or "")]

    # ---------------- inputs: what a check can read, and how much of it this building has

    def _share(self, items, has):
        items = list(items)
        return sum(1 for i in items if has(i)), len(items)

    def _bodies_of(self, *types, scoped=True):
        """(bodies, those plus every element of these types that didn't mesh, which can't be placed). Scoped for
        the elements a check limits to the scope; whole-building for those every scope reads whole."""
        bodies = len((self.bodies if scoped else self.all_bodies)(*types))
        return bodies, bodies + len(self.by_type(*types)) - len(self.all_bodies(*types))

    @cached_property
    def INPUTS(self):
        """{input name: (source, coverage)}, coverage → (how many have it, how many there are).

        A handler's Need names one of these, with the same source (the orchestrator checks both). Survey
        and operator inputs are never in a model: (0, 1) until a survey input exists for the building.
        """
        d, p = (lambda: self.doors), (lambda: [x for x in self.doors if x["passable"]])
        flights, stairs, rooms = (lambda: self.flights), (lambda: self.stairs), (lambda: self.rooms)
        out = {
            # 05: rooms and doors
            "door.passable": ("05", lambda: self._share(d(), lambda x: x["passable"] is not None)),
            "door.clear_width": ("05", lambda: self._share(p(), lambda x: x["clear"] is not None)),
            "door.overall_width": ("05", lambda: self._share(p(), lambda x: x["overall"] is not None)),
            "door.rooms": ("05", lambda: self._share(p(), lambda x: bool(x["rooms"]))),
            "door.foot_z": ("05", lambda: self._share(p(), lambda x: x["z"] is not None)),
            "door.name": ("05", lambda: self._share(d(), lambda x: bool(x["name"]))),
            "room.footprint": ("05", lambda: self._share(rooms(), lambda r: not r["poly"].is_empty)),
            "room.floor_z": ("05", lambda: self._share(rooms(), lambda r: r["z"] is not None)),
            "room.name": ("05", lambda: self._share(rooms(), lambda r: not GENERIC_ROOM.fullmatch((r["name"] or "").strip()))),
            "storeys": ("05", lambda: (len(self.storeys), len(self.storeys))),
            # 06a-06c
            "door.class": ("06a", lambda: self._share(d(), lambda x: x["cls"] is not None)),
            # 02a orients every door it reads; one whose IFC has no OperationType is "not recorded", and each check
            # names those it judges strictly (utils.geometry.swing)
            "door.orientation": ("06a", lambda: self._share((self.elements or {}).get("doors", []), lambda x: bool(x.get("orientation")))),
            "entrance.step": ("06a", lambda: self._share([x for x in (self.elements or {}).get("doors", []) if x.get("cls") == "entrance"],
                                                         lambda x: "step" in x)),   # 02a looked; None: no floor modelled
            "stair.class": ("06a", lambda: (len((self.elements or {}).get("stairs", [])),) * 2),
            "room.shape": ("06b", lambda: self._share(rooms(), lambda r: r["shape"] is not None)),
            "zone.front_doors": ("06c", lambda: self._share((self.zones or {}).get("zones", []), lambda z: bool(z.get("front_doors")))),
            # the IFC: properties
            "door.normal": ("ifc", lambda: self._share(p(), lambda x: x["normal"] is not None)),
            "door.height": ("ifc", lambda: self._share(p(), lambda x: x["height"] is not None)),
            "door.operation": ("ifc", lambda: self._share(p(), lambda x: x["operation"] not in ("NOTDEFINED", "None", ""))),
            "door.handing": ("ifc", lambda: self._share(p(), lambda x: bool(re.search(r"LEFT|RIGHT", x["operation"])))),
            "door.has_drive": ("ifc", lambda: self._share(p(), lambda x: x["has_drive"] is not None)),
            # A door with no FireRating is read as not fire-rated, so this counts rated doors, never a gap.
            "door.fire_rating": ("ifc", lambda: (sum(1 for x in p() if x["fire_rating"]),) * 2),
            "door.threshold": ("ifc", lambda: self._share(p(), lambda x: x["threshold"] is not None)),
            "door.tag": ("ifc", lambda: self._share(p(), lambda x: bool(x["tag"]))),
            "stair_flight.riser": ("ifc", lambda: self._share(flights(), lambda f: f["riser"] is not None)),
            "stair_flight.tread": ("ifc", lambda: self._share(flights(), lambda f: f["tread"] is not None)),
            "stair_flight.nosing": ("ifc", lambda: self._share(flights(), lambda f: f["nosing"] is not None)),
            "stair.type": ("ifc", lambda: self._share(stairs(), lambda s: s["type"] not in ("NOTDEFINED", "USERDEFINED", "None"))),
            # the IFC: elements and their bodies
            "stair_flight": ("ifc", lambda: self._bodies_of("IfcStairFlight", scoped=False)),
            "slab": ("ifc", lambda: self._bodies_of("IfcSlab", scoped=False)),
            "wall": ("ifc", lambda: self._bodies_of("IfcWall", scoped=False)),
            "railing": ("ifc", lambda: self._bodies_of("IfcRailing", scoped=False)),
            "ramp": ("ifc", lambda: self._bodies_of("IfcRamp", "IfcRampFlight", scoped=False)),
            "window": ("ifc", lambda: self._bodies_of("IfcWindow")),
            "curtain_wall": ("ifc", lambda: (len(self.by_type("IfcCurtainWall")),) * 2),
            "furniture": ("ifc", lambda: self._bodies_of("IfcFurnishingElement")),
            "overhead_element": ("ifc", lambda: self._bodies_of("IfcBeam", "IfcMember", "IfcCovering", "IfcFlowSegment", "IfcFlowFitting")),
            "flow_terminal": ("ifc", lambda: (len(self.by_type("IfcFlowTerminal", "IfcWasteTerminal", "IfcSanitaryTerminal")),) * 2),
            "floor_covering": ("ifc", lambda: (sum(1 for c in self.by_type("IfcCovering") if str(c.PredefinedType) == "FLOORING"),) * 2),
            "lift": ("ifc", lambda: (len(self.lifts),) * 2),
        }
        for param in ("width", "depth", "max_step", "max_riser", "climbs_stairs", "door_access", "lift_access", "height",
                      "max_slope", "max_gap", "push_force", "turning_diameter", "turn_radius", "min_tread", "detects_glass", "finds_destination"):
            out[f"robot.{param}"] = ("00", lambda param=param: self._share(self.robots.values(), lambda r: r.get(param) is not None))
        for name, source in (("door.opening_force", "survey"), ("door.closing_time", "survey"), ("lift.landing_gap", "survey"),
                             ("lift.buttons", "survey"), ("lift.car_buttons", "survey"), ("lift.api", "operator"), ("door.api", "operator"), ("door.access_control", "operator"),
                             ("door.locked", "operator"), ("route.wireless", "survey"), ("route.beacons", "survey"),
                             ("route.light_level", "survey"), ("floor.friction", "survey"), ("floor.joint_width", "survey"),
                             ("floor.reflectivity", "survey"), ("floor.colour", "survey"), ("door.unit_sign", "survey")):
            out[name] = (source, lambda: (0, 1))
        return out

    def coverage(self, name):
        """(how many have it, how many there are) for one input."""
        if name not in self.INPUTS:
            raise KeyError(f"unknown input {name!r}: add it to Context.INPUTS")
        return self.INPUTS[name][1]()
