"""What an IFC holds beyond rooms and doors, counted, for describing a building's features.

06 extracts rooms and doors for the pipeline. Stairs, ramps, lifts, railings, floors and materials are
what a building features framework also asks about, and nothing later reads them. This records what
the IFC says, and nothing more: a type's name or predefined type, never a judgement about it.

inventory() returns {"ifc", "schema", "storeys": [{name, elevation_m}], "elements": {class: count},
"types": {class: [{type, predefined, count}]}, "door_widths_m": {width: count}, "materials": [name]}.
A class the file has none of is counted as 0: "absent from this IFC", not "absent from the building".

The inventory asset (strategies/Impl/inventory_asset.py) writes it.
"""

from collections import Counter

import ifcopenshell
import ifcopenshell.util.element as element
import ifcopenshell.util.unit as unit

COUNTED = ["IfcSpace", "IfcDoor", "IfcWindow", "IfcWall", "IfcSlab", "IfcCovering", "IfcColumn"]
# Their types tell features apart: a spiral stair from a straight one, a lift from an escalator.
TYPED = ["IfcStair", "IfcStairFlight", "IfcRamp", "IfcRampFlight", "IfcTransportElement", "IfcRailing", "IfcDoor",
         "IfcSlab", "IfcCovering", "IfcBuildingElementProxy"]


def instances(f, ifc_class):
    """Instances of a class, or none if the file's schema doesn't have it (IFC2X3)."""
    try:
        return f.by_type(ifc_class)
    except RuntimeError:
        return []


def type_name(product):
    """The product's type name, or its ObjectType where it has no type object."""
    product_type = element.get_type(product)
    return (product_type.Name if product_type else None) or getattr(product, "ObjectType", None)


def predefined(product):
    """The product's PredefinedType (for a stair, SPIRAL_STAIR and so on), from itself or its type."""
    product_type = element.get_type(product)
    return getattr(product, "PredefinedType", None) or getattr(product_type, "PredefinedType", None) or getattr(product, "ShapeType", None)


def inventory(ifc_path):
    """The inventory of one IFC (module docstring)."""
    f = ifcopenshell.open(str(ifc_path))
    scale = unit.calculate_unit_scale(f)
    types = {}
    for ifc_class in TYPED:
        counts = Counter((type_name(p), predefined(p)) for p in instances(f, ifc_class))
        types[ifc_class] = [{"type": t, "predefined": d, "count": n} for (t, d), n in counts.most_common()]
    widths = Counter(round((d.OverallWidth or 0) * scale, 2) for d in instances(f, "IfcDoor"))
    return {
        "ifc": ifc_path.name,
        "schema": f.schema,
        "storeys": sorted(({"name": s.Name, "elevation_m": round((s.Elevation or 0) * scale, 3)}
                           for s in instances(f, "IfcBuildingStorey")), key=lambda s: s["elevation_m"]),
        "elements": {c: len(instances(f, c)) for c in dict.fromkeys(COUNTED + TYPED)},
        "types": types,
        "door_widths_m": {str(w): n for w, n in sorted(widths.items())},
        "materials": sorted({m.Name for m in instances(f, "IfcMaterial") if m.Name}),
    }
