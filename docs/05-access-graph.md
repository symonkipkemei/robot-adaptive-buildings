# 05 Access graph

How each robot type gets from the street to each flat's front door, and back.

```bash
python pipeline/05-access-graph/access_graph_service.py "<case>"
python pipeline/05-access-graph/06_validate.py "<case>"       # re-check a written graph
```

About 6 s per building. Writes `outputs/05-access-graph/<case>/access-graph.v4.json`.

## The graph

A node is a **zone** (the site, a common space, a flat) or an **element** a robot crosses between zones (a door,
front door, stair, ramp, lift or opening). Each zone-element link is two arcs:

- **approach**: zone to element, judged from that side;
- **leave**: element to zone.

The structure comes from the knowledge graph's adjacency, filtered to crossing elements. Checks sit where they apply,
per robot type:

| Where | What counts |
|---|---|
| space node | its floor: P1 width, M2 slope, D3 vestibule |
| element node | its non-directional passage checks (D1, P3, P4, S1, S2 ...) and the type's capabilities (does not climb, no lift access) |
| approach arc | the element's directional passage checks from that side |
| front door | nothing: it is the destination |

The navigation graph adds a witness per element (the links that cross it), the parts of a space a type can use, and
the metres to each front door.

Full definition: `pipeline/05-access-graph/00_definition/access-graph-definition.md`. Every node, arc and attribute:
`access-graph-schema.jsonc`.

## Results per robot type

| Result | Means |
|---|---|
| reach | flats whose front door the type reaches from the street |
| return | flats it can get back to the street from |
| roundTrip | both: the flats it can serve |
| oneWay | reached, but no way back |
| certain | the round trip with every Unknown check taken as a fail |
| singlePointsOfFailure | elements whose loss cuts flats off |
| depth | interactions on the way (doors, lifts) |
| metres | route length to each front door |
| fewestFixes | the fewest failing nodes or arcs to fix to open each flat not reached |

## Steps

| File | Does |
|---|---|
| `01_zones.py` | zone nodes: the site, each common space, each flat |
| `02_elements.py` | element nodes and their arcs; what cannot be built is reported |
| `03_use.py` | per robot type, a use on every node and arc: 03's checks and 00's capabilities |
| `04_navigation.py` | witnesses, space parts and metres from the navigation graph |
| `05_results.py` | the results above |
| `06_validate.py` | the graph against the schema; a graph with an error is never written |
| `_lib_/read.py` | reads a written graph back for 06 and 07, so no later step walks the graph its own way |
