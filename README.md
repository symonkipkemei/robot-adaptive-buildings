# Robot-Adaptive Buildings

How ready are buildings for service robots?

This repository holds the simulation pipeline of the MSc thesis *Robot-Adaptive Buildings: How ready are buildings
for service robots?* (IAAC, Master in Advanced Computation for Architecture and Design, MaCAD).
Author: Symon Kipkemei. Advisor: Prof. Wassim Jabi.

The pipeline reads a building's BIM model as an IFC file. It sends seven robot types through the building and
reports, for each type, which front doors it can reach from the street and come back from, and what stops it
where it cannot. It works on three graphs:

| Graph | Answers | Nodes |
|---|---|---|
| Knowledge graph | What each element is, what was measured on it, and which robot types it stops | site, storeys, spaces, zones, doors, stairs, and one check per feature, element and robot type (on [BOT](https://w3id.org/bot)) |
| Navigation graph | Where a robot body can move | points on the medial axis of the common spaces, plus a grid in each space |
| Access graph | Which robot type gets from the street to which flat, and back | zones, and the elements crossed between them (directed) |

A delivery simulation then runs every robot type to every front door, alone and under five disruptions. The
report rates each front door for each robot type.

## The robot types

Computed from a catalogue of 184 published robots (`pipeline/00-frameworks/robot/robot-catalogue.json`).

| Type | Body (width x depth) | Step | Stairs | Lift | Doors |
|---|---|---|---|---|---|
| C1 wheeled, no interface | 0.51 x 0.53 m | 20 mm | no | no | open only |
| C2 wheeled, lift and door API | 0.55 x 0.60 m | 20 mm | no | API | API |
| C3 wheeled with arm | 0.57 x 0.56 m | 20 mm | no | buttons | opens them |
| C4 wheel-legged | 0.44 x 0.82 m | 100 mm | riser up to 300 mm | no | open only |
| C5 legged (quadruped) | 0.45 x 0.88 m | 150 mm | riser up to 200 mm | no | open only |
| C6 humanoid | 0.46 x 0.21 m | 196 mm (assumed) | riser up to 196 mm (assumed) | no | open only |
| C7 morphing or hybrid | 0.41 x 0.70 m | 200 mm | riser up to 200 mm | no | open only |

## The pipeline

```
00 frameworks          robot types, building features, network thresholds, certification levels
01 building data       IFC handover; healing and validation; rooms and doors (spaces.json)
02 building analysis   02a elements, 02b rooms, 02c zones (flats and common spaces), 02d building checks
03 knowledge graph     elements, features and a verdict per robot type (RDF-ready, on BOT)
04 navigation graph    04a build (medial axis + grid), 04b label, 04c connect, 04d classify per robot type
05 access graph        street, common spaces, front doors; per robot type the ways it can use
06 simulation          every robot type to every front door, alone and under disruptions N1-N5
07 report              per front door and robot type: gate, pillars A/B/C, level, causes, fixes
```

Each step is a folder under [`pipeline/`](pipeline/). Each step reads the outputs of the steps before it, writes
its own folder in the outputs store, and imports no other step's code. How each step works:
[`docs/`](docs/README.md).

## Install

Python 3.11. IfcOpenShell is pinned to 0.8.3: other versions triangulate differently, and the graphs change.

```bash
uv venv -p 3.11 .venv
uv pip install --python .venv/bin/python -r requirements.txt
```

or with pip:

```bash
python3.11 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

## Run the example

The repository has no building models. It has a generator for a synthetic building with known answers: a
four-storey block with a central corridor, two stair cores, a lift, 19 flats and 15 placed edge cases (narrow doors,
raised thresholds, a steep stair, a dead-end store, a pinched corridor). See
[`docs/synthetic-building.md`](docs/synthetic-building.md).

```bash
.venv/bin/python run_pipeline.py --synthetic --check
```

This generates the IFC, runs steps 00 to 07, and compares the results with the expected answers. It takes about a
minute. The report is `outputs/07-certification/SYN - Synthetic Building/report.md`. The current state of the
example, including the expectations that do not hold yet, is in
[`docs/synthetic-building.md`](docs/synthetic-building.md#known-state).

## Run on your own IFC

```bash
.venv/bin/python run_pipeline.py path/to/building.ifc
.venv/bin/python run_pipeline.py path/to/building.ifc --case "Building-001"   # choose the case name
.venv/bin/python run_pipeline.py --case "Building-001" --from 04             # rerun from a step
```

The IFC is copied to `outputs/01-building-data/ifc/<case>/<case>.ifc`. Every step finds it there by the case name.
Set `RAB_OUTPUTS` to write the outputs store somewhere else.

The model must meet a few requirements: IFC4, rooms as `IfcSpace`, floors as `IfcSlab`, stairs as `IfcStair`, door
widths, and triangulated geometry. The healing step fixes some gaps and stops the run on the rest. See
[`docs/ifc-requirements.md`](docs/ifc-requirements.md). A Revit export setup that meets them is in
[`docs/revit-ifc4-export-setup.json`](docs/revit-ifc4-export-setup.json) (Revit: *Export > IFC > Modify setup >
Import*).

Each step can also run alone. The commands are in each step's page in [`docs/`](docs/README.md).

## What the outputs mean

The main result is `outputs/07-certification/<case>/`:

- `report.md`: the readable report. Per robot type: how many front doors it serves, its level, the top causes, and
  the fix that opens most doors.
- `certificate.json`: the same as data. One cell per front door and robot type.

Each cell holds:

| Field | Means |
|---|---|
| G1 | The robot type can get in from the street at all |
| A (access) | The flat is on the type's round trip in the access graph: street to front door and back. On a fail, the fewest failing elements to fix, with the cause |
| B (delivery) | One robot of the type delivers alone in the simulation, there and back |
| C (disruption) | The delivery still succeeds under each disruption: N1 a door, stair or entrance closed; N2 the lift out; N3 a person in the way; N4 a robot of the same type coming the other way; N5 a corridor door closed for 60 s |
| checks | The building checks on the route: passed, failed, unknown |

A level summarises the cells per robot type:

| Level | Name | Requires |
|---|---|---|
| 0 | Not certified | fails G1, or not every front door is delivered to (B) |
| 1 | Served | every front door delivered to, alone, there and back |
| 2 | Resilient | Level 1, and every delivery survives every disruption that applies (C) |
| 3 | Verified | Level 2, all inputs known (none assumed), nothing awaiting a survey |

The levels, gate and scores are set in
[`pipeline/00-frameworks/certification/certification.json`](pipeline/00-frameworks/certification/certification.json).
Every other output is described in [`docs/outputs.md`](docs/outputs.md).

## Limits

- The navigation graph covers the common spaces only: corridors, halls, stairs, lifts and the entrance. A robot stops
  at a flat's front door.
- Flats and common spaces are inferred from the model's shape and connectivity (02c). On a raw model this is a guess.
- Openings, ramps and lifts are read by the building checks, but not all of them reach the knowledge graph yet.
  Each gap is reported in the graph, never guessed.
- Some robot values have no published source: the C3-C7 speed (1.0 m/s) and the C6 humanoid's step and riser.
  The robot classes file marks them.
- Results depend on the IfcOpenShell version and platform, because triangulation differs.

## Repository layout

```
run_pipeline.py        one building, steps 00-07
pipeline/              the steps (00-frameworks ... 07-certification), frameworks.py, pipeline_outputs.py
docs/                  how each step works, the IFC requirements, the outputs
outputs/               written by the pipeline (git-ignored)
```

## License

GPL-3.0. See [LICENSE](LICENSE).

## Citation

Kipkemei, S. (2026). *Robot-Adaptive Buildings: How ready are buildings for service robots?* MSc thesis, Master in
Advanced Computation for Architecture and Design (MaCAD), Institute for Advanced Architecture of Catalonia (IAAC).
Advisor: Prof. Wassim Jabi.
