# 01 Building data

A building enters the pipeline as one IFC file, then is healed, validated and read into rooms and doors.

## The handover

Every source writes `outputs/01-building-data/ifc/<case>/<case>.ifc`. Later steps read only there, so they do not
care where the IFC came from. `run_pipeline.py` copies a given IFC there. The synthetic generator writes there too,
with `expected.json` beside it.

## Healing and validation

```bash
python pipeline/01-building-data/shared/data-healing/heal_data.py "<path to the handed-over IFC>"
```

Writes `outputs/01-building-data/shared/data-healing/<case>.ifc` (the healed copy) and `<case>.check.txt` (what
healing changed, then what validation found). The original IFC is never changed. It exits 1 on any FAIL, which stops
the pipeline.

The healing jobs run in order, each on the last one's result. Each is one strategy, listed in
`strategies/healing_registry.py`:

| Job | Does |
|---|---|
| tessellate surfaces | replaces every curved body (`IfcAdvancedBrep`) with triangles. TopologicPy's IFC reader skips curved bodies silently, so without this doors, stairs and furniture can vanish |
| recover openings | gives a door with no body to each wall hole nothing fills, so the rooms on either side are joined. A recess (a hole that does not go through the wall) is skipped |
| recover spaces | finds enclosed places with no `IfcSpace` (walls, columns, doors and curtain walls cut 1.2 m above each storey) and adds a room where a door reaches it. A gap no door reaches is left (a shaft). A gap a stair covers becomes a stair room, one per storey |
| recover lift shafts | where a lift is modelled only by stacked landing doors, adds a room for the shaft at each stop |

A recovered room is marked (`Pset_SpaceRecovery`), and `spaces.json` keeps the mark, so results can tell recovered
rooms from modelled ones. A split-rooms job (a room drawn over several rooms) exists but is not enabled.

Then validation checks the healed file against R1-R9: see [ifc-requirements.md](ifc-requirements.md).

## Data assets

```bash
python pipeline/01-building-data/shared/data-assets/export_assets.py "<case>"
```

Writes `outputs/01-building-data/shared/data-assets/<case>/spatial/`:

- `spaces.json`: every room (id `R<Name>`, storey, outline, floor height, area) and every door (id `D<step id>`,
  clear width, height, the rooms it joins, position). Its schema is `model/spaces.schema.json`.
- `inventory.json`: what else the IFC holds, by type.

Doors are joined to rooms within 0.3 m at the door's level, across the wall within 1 m, or down a short stair.
