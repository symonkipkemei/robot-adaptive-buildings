# 03 Knowledge graph

One graph per building of what its things are, what was measured on them, and which robot types they stop. Nothing
is measured here: this step joins the outputs of 00, 01 and 02 into one graph.

```bash
python pipeline/03-knowledge-graph/knowledge_graph_service.py "<case>"
python pipeline/03-knowledge-graph/05_validate.py "<case>"      # re-check a written graph
```

## Steps

`knowledge_graph_service.py` runs them in order:

| File | Does |
|---|---|
| `00_ontology/` | the ontology: `ontology-structure.md` (why each choice), `ontology-schema.jsonc` (every term; the validator reads it) |
| `01_tbox.py` | robot types (`rr:RobotType`) and features (`rr:Feature`), once for all buildings: `tbox.json`, `tbox.ttl` |
| `02_spatial.py` | `bot:Site`, `bot:Building`, `bot:Storey`, `bot:Space`, `bot:Zone` (Flat or CommonParts) |
| `03_elements/` | one file per element kind: doors, openings, stairs, ramps, lifts |
| `04_checks.py` | one `rr:Check` per verdict 02d gave: feature x element (or space) x robot type, and per side for a directional feature |
| `05_validate.py` | the graph against the schema. A graph with an error is never written |
| `06_export.py` | RDF Turtle |

## The graph

Nodes follow [BOT](https://w3id.org/bot) for the spatial part, plus `elt:` for elements and `rr:` for robot
readiness:

- `bot:Space` has x, y, z, area, width; `bot:Zone` is a Flat or the CommonParts.
- `elt:Door` has role (Entrance, FireEscape, UnitFrontDoor, LiftDoor, Internal, Cupboard), clear width, height,
  operation. `elt:Stair` has runs, treads, total rise, lower and upper storey.
- `rr:Check` has a `verdict` (Pass, Fail, Unknown) and, on a fail, the `value`, the `expected` limit and a
  `proposal`.

Data sits on nodes. Edges carry only their type (`bot:adjacentElement`, `elt:frontDoor`, `rr:element`,
`rr:approachedFrom` ...). Load it with networkx:

```python
import json, networkx as nx
g = nx.node_link_graph(json.load(open("knowledge-graph.v5.json")), edges="edges", multigraph=True)
```

The graph lists in `reported` what it leaves out rather than guess: a stair with both ends in one space, an element
kind no step reads yet, a reference with no node. The RDF namespaces are placeholders under `example.org`. A
building's IRIs use a hash of the case name, never the name itself.

## To extend

A new element kind: its term in the schema, one file in `03_elements/` with `add(build)`, and its name in
`03_elements/__init__.py`. A new feature: add it to the building features catalogue; 01_tbox and 04_checks pick it up.
