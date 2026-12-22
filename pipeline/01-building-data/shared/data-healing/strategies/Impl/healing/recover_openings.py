"""Heals the IFC: gives a door to every hole in a wall that is a passage with no door (utils/wall_openings.py).

Later steps know a passage only through a door. 05 reads a door with no body by the hole it fills, as it does Revit's
door-opening families, so each recovered door is just that: an IfcDoor with no body, filling the hole, as wide and as
tall as the hole (so a low one isn't passable), on the storey its foot stands on, and marked Pset_DoorRecovery so a
recovered door can always be told from a modelled one. It runs before rooms are recovered, so a gap these doors reach
gets a room, if the door is tall enough to walk through (utils/space_gaps.py).
"""

import ifcopenshell
import ifcopenshell.geom
import ifcopenshell.guid
import ifcopenshell.util.unit

from utils import space_gaps, wall_openings

RECOVERY_PSET = "Pset_DoorRecovery"


def add_door(f, hole, storey, unit):
    door = f.create_entity("IfcDoor", GlobalId=ifcopenshell.guid.new(), Name="Recovered opening",
                           ObjectPlacement=f.createIfcLocalPlacement(None, f.createIfcAxis2Placement3D(
                               f.createIfcCartesianPoint((hole.x / unit, hole.y / unit, hole.z0 / unit)), None, None)),
                           OverallWidth=hole.width / unit, OverallHeight=(hole.z1 - hole.z0) / unit, PredefinedType="DOOR")
    f.create_entity("IfcRelFillsElement", GlobalId=ifcopenshell.guid.new(), RelatingOpeningElement=hole.elements[0],
                    RelatedBuildingElement=door)
    f.create_entity("IfcRelContainedInSpatialStructure", GlobalId=ifcopenshell.guid.new(), RelatedElements=[door],
                    RelatingStructure=storey)
    flag = f.createIfcPropertySingleValue("Recovered", None, f.create_entity("IfcBoolean", True), None)
    layers = f.createIfcPropertySingleValue("Openings", None, f.create_entity("IfcText", " ".join(f"#{o.id()}" for o in hole.elements)), None)
    pset = f.create_entity("IfcPropertySet", GlobalId=ifcopenshell.guid.new(), Name=RECOVERY_PSET, HasProperties=[flag, layers])
    f.create_entity("IfcRelDefinesByProperties", GlobalId=ifcopenshell.guid.new(), RelatedObjects=[door], RelatingPropertyDefinition=pset)
    return door


def heal(source, target):
    """Writes target with the recovered doors; returns one line on the total, then one per door."""
    f = ifcopenshell.open(str(source))
    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    unit = ifcopenshell.util.unit.calculate_unit_scale(f)
    holes = wall_openings.find(f, space_gaps.slab_bodies(f, settings), space_gaps.curtain_walls(f, settings)[0])
    storeys = sorted(f.by_type("IfcBuildingStorey"), key=lambda s: s.Elevation or 0)
    lines = [f"recovered {len(holes)} door(s) in wall openings with none"]
    for hole in holes:
        storey = max((s for s in storeys if (s.Elevation or 0) * unit <= hole.z0 + space_gaps.SAME_STOREY), default=storeys[0],
                     key=lambda s: s.Elevation or 0)
        door = add_door(f, hole, storey, unit)
        lines.append(f"  D{door.id()} {hole.width:.2f} x {hole.z1 - hole.z0:.2f} m at ({hole.x:.1f}, {hole.y:.1f}) on {storey.Name}"
                     + ("" if hole.z1 - hole.z0 >= 1.8 else ", too low to walk through")
                     + (f", {len(hole.elements)} wall layers" if len(hole.elements) > 1 else ""))
    f.write(str(target))
    return "\n".join(lines)
