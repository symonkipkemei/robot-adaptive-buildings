# Outputs

Every step writes to one store: `outputs/` at the repository root, or the folder in `RAB_OUTPUTS`. A step's folder
mirrors its path under `pipeline/`. The store is git-ignored: it holds building data.

| Path under `outputs/` | Step | Holds |
|---|---|---|
| `00-frameworks/robot/robot-classes.json` | 00 | robot types C1-C7 and the probe: body, limits, and one limit per feature with its basis and source |
| `01-building-data/ifc/<case>/<case>.ifc` | 01 | the handed-over IFC (and `expected.json` for the synthetic building) |
| `01-building-data/shared/data-healing/<case>.ifc` | 01 | the healed IFC every later step reads |
| `01-building-data/shared/data-healing/<case>.check.txt` | 01 | what healing changed; R1-R9 results |
| `01-building-data/shared/data-assets/<case>/spatial/spaces.json` | 01 | rooms and doors |
| `01-building-data/shared/data-assets/<case>/spatial/inventory.json` | 01 | element counts by IFC type |
| `02-building-analysis/02a-element-classification/<case>/elements.json` | 02a | door classes, entrances and their steps, door orientation, stairs |
| `02-building-analysis/02b-room-classification/<case>/rooms.json` | 02b | each room: circulation or room, and why |
| `02-building-analysis/02c-zone-classification/<case>/zones.json` | 02c | flats, common spaces, front doors |
| `02-building-analysis/02d-building-checks/<case>/building-checks.json` | 02d | per feature: status, findings per element and robot type, proposals, input coverage |
| `__results__/building-analysis/` | 02 | per case: a copy of the above and `run.json`; across cases: `index.json`, `feature-status.csv`, `input-coverage.csv` |
| `03-knowledge-graph/tbox.json`, `tbox.ttl` | 03 | robot types and features, shared by all buildings |
| `03-knowledge-graph/<case>/knowledge-graph.v5.json`, `.ttl` | 03 | the knowledge graph (networkx node-link JSON, and RDF Turtle) |
| `04-navigation-graph/04a-build/<case>/graphs/building.json` | 04a | medial axis, grid and stitches, per level |
| `04-navigation-graph/04a-build/<case>/report/` | 04a | the graph's report: size, doors reached, room for two, a plan per level |
| `04-navigation-graph/04b-label/<case>/graphs/building.json` | 04b | the same graph, each node with its room |
| `04-navigation-graph/04c-connect/<case>/graphs/building.json` | 04c | the building graph: levels joined, door nodes, street, lifts |
| `04-navigation-graph/04c-connect/<case>/summary.json` | 04c | counts, per door its node and links, storeys each type reaches |
| `04-navigation-graph/04d-classify/<case>/class-network.json` | 04d | per robot type, per link: usable, or the cause |
| `05-access-graph/<case>/access-graph.v4.json` | 05 | the access graph and its results per robot type |
| `06-simulation/<case>/deliveries.json` | 06 | per front door and type: B (alone, there and back) and C (each disruption) |
| `06-simulation/<case>/delivery-runs.json` | 06 | the traces of those runs |
| `07-certification/<case>/certificate.json` | 07 | per front door and type: G1, A, B, C, scores, causes, fixes; per type: level |
| `07-certification/<case>/report.md` | 07 | the readable report |

## Reading a result back to its cause

1. `report.md` names a front door and a cause, for example "C1: D1 Fail at D1012 (clear width 0.53 m, needs 0.61 m)".
2. `knowledge-graph.v5.json` has the `rr:Check` node for that feature, element and type, with `value`, `expected`
   and `proposal`.
3. `class-network.json` shows which navigation links that check closes.
4. `access-graph.v4.json` shows which flats lose their round trip because of it (`singlePointsOfFailure`,
   `fewestFixes`).
