# 04 Navigation graph

Where a robot body can move, and which links each robot type can use. Built once with no robot sizes. Each link
stores its clearance; 04d decides per robot type what fits.

The graph is **hybrid, on the common spaces only**: the medial axis of the corridors, halls, stairs, lifts and
entrance, plus a grid in each of those rooms. A robot changes room on the medial axis. A doorway holds only the
medial axis, so every route between two rooms passes the door's node.

```bash
N=pipeline/04-navigation-graph
python $N/04a-build-graph/build_graph_service.py "<case>"        # 10 s to 2 min
python $N/04b-label-graph/label_graph_service.py "<case>"
python $N/04c-connect-graph/connect_graph_service.py "<case>"
python $N/04d-classify-graph/classify_graph_service.py "<case>"  # after 03
```

Every node and link kind, its fields and which substep writes it: `pipeline/04-navigation-graph/navigation-graph-schema.jsonc`.

## 04a Build

| File | Does |
|---|---|
| `01_model.py` | reads the IFC with TopologicPy (`IFC.NavigationModel`): walkable faces (slab tops, treads, landings), obstacles cut at body height (0.1 m), stairs. Per level, the **free floor**: faces minus obstacles |
| `02_scope.py` | the **scope**: the free floor cut to the common rooms (from 02c), plus a 0.5 m box across each door off them |
| `03_medial.py` | the **medial axis** of the scope (shapely's Voronoi). Each point and link stores its clearance, measured to the free floor's walls |
| `04_grid.py` | a **grid** in each room, at the room's width / 8 (between 0.0625 and 0.5 m). No grid in a doorway. Grid links join points of one room only |
| `05_stitch.py` | **stitches**: each grid point within half its spacing of the axis is linked to the nearest axis node |
| `report.py` | what the graph offers each robot type (doors reached, room for two side by side); not part of the graph |

Writes `04a-build/<case>/graphs/building.json`: nodes `[x, y, z, storey, kind, group]`, links
`[a, b, length, kind, clearance, rise]`, and per level the data 04c needs.

## 04b Label

`01_rooms.py` gives each node the room it stands in: the smallest room whose footprint covers it, if the node is
between 0.3 m below and 1.5 m above that room's floor. A doorway node gets no room.

## 04c Connect

| File | Does |
|---|---|
| `01_steps.py` | joins split levels on one storey that meet in plan and differ by up to 0.5 m: a `step` link, its rise the height difference |
| `02_stairs.py` | a node per tread and landing, linked up each flight (`stair` links); each flight's foot and top joined to the medial axis |
| `03_doors.py` | one `door` node on the medial link that crosses each door |
| `04_street.py` | each entrance's and fire escape's outside point (02a) linked to its door node, carrying 02a's step |
| `05_lifts.py` | lift doors stacked in plan become a lift; its stops are joined by `lift` links |

Writes `04c-connect/<case>/graphs/building.json` and `summary.json`.

## 04d Classify

Marks every link usable or not for every robot type, with the cause. A link is unusable for the first of these that
holds:

| Cause | Test |
|---|---|
| body | its clearance is under half the type's width plus the 0.05 m margin |
| stairs | a stair link, and the type does not climb, or the riser is over its limit |
| step | a level change over the type's step limit |
| lift | a lift link, and the type cannot call a lift |
| building check | the door, stair or room it passes fails a `passage` feature for the type (from the knowledge graph) |

A front door is the exception. Its own failures are lifted when a robot delivers to it, and its `doorstep` failures
apply only then.

Writes `04d-classify/<case>/class-network.json`: `causes`, `network` (per type, a cause index per link, or -1 if
usable), `directed` (causes that depend on the direction of crossing), `stair_of`, `doorstep`, and `joins` (how many
knowledge-graph rooms and doors were found on the graph by id).
