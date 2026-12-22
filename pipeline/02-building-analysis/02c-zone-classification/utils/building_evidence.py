"""What zone classification reads about one case, gathered in one place. Data only past this point."""

import json
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import ifcopenshell
from shapely.geometry import MultiPolygon, Polygon
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))   # pipeline/: pipeline_outputs
from pipeline_outputs import outputs  # noqa: E402

FEATURES = Path(__file__).parents[3]
SPACES = outputs("01-building-data/shared/data-assets")
SPATIAL = FEATURES / "02-building-analysis"


@dataclass(frozen=True)
class BuildingEvidence:
    rooms: dict             # id -> {storey, z, area, ...} from 05
    footprints: dict        # id -> shapely footprint
    doors: list             # 01's doors, each with its 02a class as "cls"
    door_boundaries: list   # the set of rooms each IfcDoor bounds in the IFC, which covers doors with no body
    circulation: list       # rooms 02b's shape calls circulation


def footprint(points):
    """A 05 footprint as a shape: one ring, or a list of rings for a room in pieces."""
    return (Polygon(points) if not isinstance(points[0][0], list) else MultiPolygon([Polygon(p) for p in points])).buffer(0)


def door_boundaries(ifc_path):
    """The rooms each door bounds, from the IFC's space boundaries."""
    rooms = defaultdict(set)
    for boundary in ifcopenshell.open(str(ifc_path)).by_type("IfcRelSpaceBoundary"):
        element = boundary.RelatedBuildingElement
        if element is not None and element.is_a("IfcDoor"):
            rooms[element.id()].add(f"R{boundary.RelatingSpace.Name}")
    return list(rooms.values())


def read(case, ifc_path):
    spaces = json.load(open(SPACES / case / "spatial" / "spaces.json"))
    elements = json.load(open(outputs("02-building-analysis/02a-element-classification") / case / "elements.json"))
    shapes = json.load(open(outputs("02-building-analysis/02b-room-classification") / case / "rooms.json"))
    classes = {door["id"]: door["cls"] for door in elements["doors"]}
    return BuildingEvidence(
        rooms={room["id"]: room for room in spaces["rooms"]},
        footprints={room["id"]: footprint(room["footprint"]) for room in spaces["rooms"]},
        doors=[door | {"cls": classes.get(door["id"])} for door in spaces["doors"]],
        door_boundaries=door_boundaries(ifc_path),
        circulation=[room["id"] for room in shapes["rooms"] if room["shape"] == "circulation"],
    )
