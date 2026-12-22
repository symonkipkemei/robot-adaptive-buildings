# IFC requirements

What a model must contain for the pipeline to give correct results. The healing step checks R1-R9 on every model
(`pipeline/01-building-data/shared/data-healing/strategies/Impl/validation/export_requirements.py`).

- FAIL: the pipeline would give wrong results. The run stops. Fix the model and export again.
- WARN: it runs, with a weaker result.
- INFO: recorded only.

| ID | Requirement | Level | Why |
|---|---|---|---|
| R1 | IFC4 (Design Transfer View) | FAIL | One schema for every case; IFC2X3 cannot hold some types the pipeline reads |
| R2 | Triangulated geometry: no `IfcAdvancedBrep`, no boolean bodies the healing step cannot replace | FAIL | TopologicPy skips curved bodies silently, and one failed boolean cut aborts the navigation model |
| R3 | Rooms as `IfcSpace` (space boundaries: WARN if missing) | FAIL | Results are per room; rooms label the navigation graph |
| R4 | Rooms named | WARN | Room classification is compared with the model's names |
| R5 | Zones | INFO | Flats are worked out in step 02c; any `IfcZone` is only reported |
| R6 | Floors as `IfcSlab`, stairs as `IfcStair` / `IfcStairFlight` | FAIL | Robots walk only on slab tops and stair treads |
| R7 | Lifts as `IfcTransportElement` (ELEVATOR) or doors named as lift doors | INFO | Lift links are built from them |
| R8 | Doors with `OverallWidth`, and `Pset_DoorCommon.IsExternal` on entrances | WARN | Widths give the clear opening; `IsExternal` marks the street side |
| R9 | Furniture and fittings exported | WARN | They are the obstacles that make rooms too tight |

## Modelling notes

These are not checked, but they change results:

- A stair should land on a floor. A top tread is joined to a floor within 0.75 m and one riser.
- Level changes at doors are real steps. Model thresholds and porch slabs as built.
- Storey elevations do not need to match every slab: nodes are placed by their own height.

## From Revit

[`revit-ifc4-export-setup.json`](revit-ifc4-export-setup.json) is a Revit IFC export setup that meets R1-R3: IFC4
Design Transfer View, rooms in 3D, 1st-level space boundaries, base quantities, and "Use only triangulation". Import
it in Revit: *Export > IFC > Modify setup > Import*. Export from a 3D view where rooms, furniture and fittings are
visible.
