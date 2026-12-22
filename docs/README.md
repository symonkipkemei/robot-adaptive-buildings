# How the pipeline works

One page per step. Each step is a folder under [`pipeline/`](../pipeline/). It reads the outputs of the steps
before it through [`pipeline_outputs.py`](../pipeline/pipeline_outputs.py), writes its own folder in the outputs
store, and imports no other step's code.

| Step | Page | Writes |
|---|---|---|
| 00 Frameworks | [00-frameworks.md](00-frameworks.md) | `robot-classes.json` |
| 01 Building data | [01-building-data.md](01-building-data.md) | the healed IFC, `spaces.json` |
| 02 Building analysis | [02-building-analysis.md](02-building-analysis.md) | `elements.json`, `rooms.json`, `zones.json`, `building-checks.json` |
| 03 Knowledge graph | [03-knowledge-graph.md](03-knowledge-graph.md) | `knowledge-graph.v5.json`, `.ttl`, `tbox.json` |
| 04 Navigation graph | [04-navigation-graph.md](04-navigation-graph.md) | `graphs/building.json`, `class-network.json` |
| 05 Access graph | [05-access-graph.md](05-access-graph.md) | `access-graph.v4.json` |
| 06 Simulation | [06-simulation.md](06-simulation.md) | `deliveries.json`, `delivery-runs.json` |
| 07 Report | [07-report.md](07-report.md) | `certificate.json`, `report.md` |

Also:

- [ifc-requirements.md](ifc-requirements.md): what an IFC must contain.
- [synthetic-building.md](synthetic-building.md): the generated test building and its edge cases.
- [outputs.md](outputs.md): every output file, by step.

## Words used

| Word | Means |
|---|---|
| case | one building, named after its IFC file |
| robot type, class | one of C1-C7 (and the probe, a body-less reference) |
| feature | a building attribute a robot depends on, with an id (D1 door clear width, P3 threshold height, S1 stair riser ...) |
| fit rule | how a feature's limit is built from a robot type's values: "D1 clear width >= width + 2 x 0.05 m margin" |
| role | what a failing feature does: `passage` closes the way, `doorstep` matters only at the door being delivered to, `flag` is reported only |
| verdict | Pass, Fail or Unknown, per feature, element and robot type |
| front door | a flat's entrance door; the destination of every delivery |
| common space | a corridor, hall, stair, lift or lobby outside every flat |
| zone | a flat, or the common parts |

## The three graphs join on ids

A navigation link carries the door it passes (`D1012`). A navigation node carries the room it is in (`R30`). Both
are nodes in the knowledge graph. The access graph's nodes are the knowledge graph's zones and elements. So a
result in one graph can be traced to the others by id.
