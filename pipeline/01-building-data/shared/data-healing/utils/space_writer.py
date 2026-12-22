"""How a recovered room goes into the IFC: an IfcSpace on its storey, marked so it can always be told apart."""

import ifcopenshell.guid
import shapely
import ifcopenshell.util.unit
from shapely.geometry.polygon import orient

RECOVERY_PSET = "Pset_SpaceRecovery"


def mesh_of(footprint, z0, z1):
    """(points, triangles, 1-based) of the footprint extruded from z0 to z1, faces pointing outwards."""
    points, index = [], {}

    def point(x, y, z):
        key = (round(x, 6), round(y, 6), z)
        if key not in index:
            points.append([x, y, z])
            index[key] = len(points)
        return index[key]

    triangles = []
    for triangle in shapely.constrained_delaunay_triangles(footprint).geoms:
        a, b, c = list(orient(triangle).exterior.coords)[:3]
        triangles.append((point(*a, z1), point(*b, z1), point(*c, z1)))
        triangles.append((point(*c, z0), point(*b, z0), point(*a, z0)))
    outline = orient(footprint)
    for ring in [outline.exterior, *outline.interiors]:
        for a, b in zip(ring.coords[:-1], ring.coords[1:]):
            triangles.append((point(*a, z0), point(*b, z0), point(*b, z1)))
            triangles.append((point(*a, z0), point(*b, z1), point(*a, z1)))
    return points, triangles


def next_names(f):
    """Numbers after the highest room number, so a recovered room's id can't clash with a modelled one."""
    numbers = [int(space.Name) for space in f.by_type("IfcSpace") if (space.Name or "").isdigit()]
    number = max(numbers, default=0)
    while True:
        number += 1
        yield str(number)


def add_space(f, gap, name, stair=False, lift=False, split_from=None):
    """Adds the gap to the file as an IfcSpace. IFC4 only: IFC2X3 has no triangulated face set, and R1 fails it anyway."""
    unit = ifcopenshell.util.unit.calculate_unit_scale(f)
    context = next(c for c in f.by_type("IfcGeometricRepresentationSubContext") if c.ContextIdentifier == "Body")
    points, triangles = mesh_of(gap.footprint, gap.z0, gap.z1)
    mesh = f.createIfcTriangulatedFaceSet(f.createIfcCartesianPointList3D([[c / unit for c in p] for p in points]),
                                          None, True, triangles, None)
    body = f.createIfcShapeRepresentation(context, "Body", "Tessellation", [mesh])
    origin = f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((0.0, 0.0, 0.0)), None, None)
    space = f.create_entity("IfcSpace", GlobalId=ifcopenshell.guid.new(), Name=name, LongName="Recovered split" if split_from else "Recovered lift" if lift else "Recovered stair" if stair else "Recovered",
                            ObjectPlacement=f.createIfcLocalPlacement(None, origin),
                            Representation=f.createIfcProductDefinitionShape(None, None, [body]), CompositionType="ELEMENT")
    f.create_entity("IfcRelAggregates", GlobalId=ifcopenshell.guid.new(), RelatingObject=gap.storey, RelatedObjects=[space])
    recovered = f.createIfcPropertySingleValue("Recovered", None, f.create_entity("IfcBoolean", True), None)
    on_stair = f.createIfcPropertySingleValue("Stair", None, f.create_entity("IfcBoolean", stair), None)
    a_lift = f.createIfcPropertySingleValue("Lift", None, f.create_entity("IfcBoolean", lift), None)
    pset = f.create_entity("IfcPropertySet", GlobalId=ifcopenshell.guid.new(), Name=RECOVERY_PSET, HasProperties=[recovered, on_stair, a_lift]
                             + ([f.createIfcPropertySingleValue("SplitFrom", None, f.create_entity("IfcLabel", split_from), None)] if split_from else []))
    f.create_entity("IfcRelDefinesByProperties", GlobalId=ifcopenshell.guid.new(), RelatedObjects=[space], RelatingPropertyDefinition=pset)
    return space
