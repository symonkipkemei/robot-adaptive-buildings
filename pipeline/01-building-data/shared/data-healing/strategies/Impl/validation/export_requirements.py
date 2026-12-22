"""Validates the healed IFC against the thesis export requirements (docs/ifc-requirements.md).

FAIL = the pipeline gives wrong results; WARN = it runs, but a result is weaker; INFO = for the case record.
"""

import ifcopenshell
import ifcopenshell.util.element as element

from utils.advanced_brep import has_advanced_brep, has_boolean

GENERIC = {"", "room", "space", "none"}


def _by_type(f, t):
    """Instances of an IFC type, or none if the file's schema doesn't have it (IFC2X3)."""
    try:
        return f.by_type(t)
    except RuntimeError:
        return []


def validate(path):
    f = ifcopenshell.open(str(path))
    by_type = lambda t: _by_type(f, t)
    out = []
    say = lambda level, req, msg: out.append((level, req, msg))

    say("PASS" if f.schema == "IFC4" else "FAIL", "R1 schema", f.schema)

    # Products that still use one, not the entities in the file: tessellation replaces each body but
    # leaves the old B-rep behind, unreferenced, and TopologicPy only reads what a product uses.
    curved = [p for p in by_type("IfcProduct") if not p.is_a("IfcOpeningElement") and has_advanced_brep(p)]
    say("PASS" if not curved else "FAIL", "R2 triangulated geometry",
        f"{len(curved)} products with an IfcAdvancedBrep body" + (
            " (TopologicPy skips them, and tessellation could not replace them: see the failures at the top of this report)" if curved else ""))
    cut = [p for p in by_type("IfcProduct") if not p.is_a("IfcOpeningElement") and has_boolean(p)]
    say("PASS" if not cut else "FAIL", "R2 no boolean bodies",
        f"{len(cut)} products with an IfcBooleanResult body" + (
            " (one failed cut in TopologicPy aborts step 03, and tessellation could not replace them)" if cut else ""))

    spaces = by_type("IfcSpace")
    say("PASS" if spaces else "FAIL", "R3 rooms", f"{len(spaces)} IfcSpace")
    bounds = len(by_type("IfcRelSpaceBoundary"))
    say("PASS" if bounds else "WARN", "R3 space boundaries", f"{bounds} IfcRelSpaceBoundary")

    named = [s for s in spaces if (s.LongName or s.Name or "").strip().lower() not in GENERIC]
    say("PASS" if spaces and len(named) == len(spaces) else "WARN", "R4 room names",
        f"{len(named)} of {len(spaces)} rooms have a real name")
    in_zone = {s.id() for z in by_type("IfcZone") for r in z.IsGroupedBy for s in r.RelatedObjects if s.is_a("IfcSpace")}
    say("INFO", "R5 flats (IfcZone)",
        f"{len(in_zone)} of {len(spaces)} rooms in an IfcZone; {len(by_type('IfcZone'))} zones. Not needed: 02c works out the flats")

    storeys = by_type("IfcBuildingStorey")
    slabs = [s for s in by_type("IfcSlab") if s.PredefinedType != "ROOF"]
    say("PASS" if slabs else "FAIL", "R6 floors as slabs", f"{len(slabs)} IfcSlab (not roofs), {len(storeys)} storeys")
    stairs = len(by_type("IfcStair")) + len(by_type("IfcStairFlight"))
    say("PASS" if stairs or len(storeys) < 2 else "FAIL", "R6 stairs", f"{stairs} IfcStair/IfcStairFlight")
    lifts = [e for e in by_type("IfcTransportElement")
             if e.PredefinedType == "ELEVATOR" or any(k in f"{e.Name} {e.ObjectType}".lower() for k in ("lift", "elevator"))]
    say("INFO", "R7 lifts", f"{len(lifts)} lift(s) as IfcTransportElement")

    doors = by_type("IfcDoor")
    widths = [d for d in doors if d.OverallWidth]
    say("PASS" if doors and len(widths) == len(doors) else "WARN", "R8 door widths", f"{len(widths)} of {len(doors)} doors have OverallWidth")
    external = [d for d in doors if element.get_pset(d, "Pset_DoorCommon", "IsExternal")]
    say("PASS" if external else "WARN", "R8 entrance doors", f"{len(external)} doors with Pset_DoorCommon.IsExternal")
    no_body = [d for d in doors if not d.Representation]
    if no_body:
        say("WARN", "R8 door geometry", f"{len(no_body)} doors without geometry")

    obstacles = {t: len(by_type(t)) for t in ("IfcFurniture", "IfcFurnishingElement", "IfcSanitaryTerminal", "IfcFlowTerminal", "IfcRailing")}
    say("PASS" if obstacles["IfcFurnishingElement"] or obstacles["IfcFurniture"] else "WARN", "R9 furniture and fittings",
        ", ".join(f"{k} {v}" for k, v in obstacles.items() if v) or "none exported (is the 3D view hiding them?)")
    return out
