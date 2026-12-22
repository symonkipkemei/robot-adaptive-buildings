# Step 05 access graph: the definition

*v4, 2026-12-06. The access graph in **node form**: zones and the elements a robot crosses between them are both nodes.
Built from the step 03 knowledge graph (ontology v5,
[`ontology-structure.md`](../../03-knowledge-graph/00_ontology/ontology-structure.md)) by
[`access_graph_service.py`](../access_graph_service.py). Gives the graph's scope, nodes,
edges, attributes, assumptions and boundaries.*

*Every node, arc and attribute, with its type and an example: [`access-graph-schema.jsonc`](access-graph-schema.jsonc).*

---

## The principle

> **A node is a zone or an element a robot crosses between zones. Each zone–element link is two arcs: approach
> (zone → element), judged from that side, and leave (element → zone).**

In BOT terms the zone nodes are `bot:Site`, `bot:Space` and the flat as a `bot:Zone`; the element nodes are the
`bot:Element`s that are adjacent to two zones (`bot:adjacentElement`) **and let a body cross between them**: a door,
stair, ramp, lift or opening. A wall is adjacent to two zones but crosses nothing, so it is not in the graph.

```
  site ─▶ ◆ entrance ─▶ lobby ─▶ ◆ door ─▶ corridor ─▶ ◆ front door ─▶ flat F1
            ◀─            ◀─         ◀─              ◀─               ◀─
                           │                    │
                         ▲ lift               ▲ stair
                           │                    │
                         lobby L2 ─▶ ◆ door ─▶ corridor L2 ─▶ ◆ front door ─▶ flat F7

  ◆ ▲ element nodes; every link is two arcs: approach (towards the element) and leave (away from it)
```

**Why elements are nodes** (v3 drew each element as an edge; the two forms hold the same connectivity, one is the other
with each element node merged into a line):
- **The checks sit on a thing.** An element node carries its checks like the knowledge graph's element does; an edge
  in RDF can't carry attributes.
- **Direction has a place.** The side a robot comes from is the approach arc: push or pull, the side a card reader
  faces, the call button at a lift stop.
- **Losing an element is losing one node.** Single points of failure are one node-removal search, for elements and
  spaces alike.
- **A lift is one node,** with an approach and a leave arc at each stop (v3: one arc per ordered pair of stops, 12 for
  four stops).
- **A broken element stays visible.** An element the knowledge graph gives one end is a node with one link, reported;
  as an edge it simply vanished.

The same structure is TopologicPy's `IFC.AccessGraph(viaConnectingElements=True)`; space syntax and IndoorGML draw it
with the element as an edge.

**Three levels, one chain of filters** (Lee 2004; IndoorGML; space syntax's access graph is one of permeability):

| Level | Two spaces are linked when | Where it lives |
|---|---|---|
| adjacency | they share a boundary, walls included | the knowledge graph (`bot:adjacentElement`), not here |
| connectivity | an element lets a body cross between them | **the access graph's structure** (§2, §3): the same for every robot type |
| accessibility | that crossing, from that side, works for this robot type | **the access graph's use per robot type** (§4) |

The access graph is the knowledge graph's adjacency filtered to crossing elements, with each robot type's verdicts on
top. It answers what the knowledge graph can't: **route questions** (§5), which depend on every element between the
street and a flat and on every alternative way round a failing one.

"Crosses" covers more than passing through: a robot opens a door, climbs a stair, calls and rides a lift. What that asks
of the robot is the element's checks; how it unfolds in time is behaviour, and belongs to the simulation (06).

---

## 1. Scope and boundary

| | |
|---|---|
| **Starts** | at `bot:Site`, the street: one node, whatever the number of entrances |
| **Ends** | at each flat (`bot:Zone`, `zoneType: Flat`), one node per flat. A flat is never opened up: the robot stops at its front door (Jabi, 11-03 and 12-01) |
| **Between** | the common circulation: every `bot:Space` in the `CommonParts` zone, and the elements between them |
| **Leaves out** | rooms inside flats; doors inside a flat; a flat's other doors (balcony, back); cupboard doors; walls; geometry (the navigation graph's, step 04) |
| **Is not stored** in the knowledge graph | it is worked out from it (ontology §5): a derived graph, not RDF |

## 2. Nodes

| Layer | Type | One per | From the knowledge graph |
|---|---|---|---|
| zone | `site` | the street | `bot:Site` |
| zone | `space` | common space: corridor, lobby, vestibule, stair core, lift lobby | `bot:Space` in the `CommonParts` `bot:Zone` |
| zone | `flat` | flat | `bot:Zone` with `zoneType: Flat` (all its rooms are one node) |
| element | `door` | door between two common spaces, or an entrance or fire escape to the site | `elt:Door`, role `Internal`, `Entrance`, `FireEscape` (a door with no role is taken as `Internal` and reported) |
| element | `front` | a flat's front door | `elt:Door`, role `UnitFrontDoor`, with `elt:frontDoor` from its flat |
| element | `stair` | stair (one element, flights and landings included, ontology v5) | `elt:Stair` |
| element | `ramp` | ramp | `elt:Ramp` |
| element | `lift` | lift | `elt:Lift` |
| element | `opening` | a doorless hole in a wall reaching the floor | `elt:Opening` |

**Node attributes:** id, layer, type, the knowledge-graph id (`ref`, `globalId` for spaces), storey, `x, y, z`; per
robot type its use (§4); for spaces, per robot type, its parts (§6).

## 3. Arcs

For each element and each zone adjacent to it (`bot:adjacentElement`, a space mapped to its zone node):

| Role | Tail → head | Meaning |
|---|---|---|
| `approach` | zone → element | the robot comes up to the element from this zone; judged from this side |
| `leave` | element → zone | the robot comes out of the element into this zone |

A **crossing** is an approach from one zone followed by a leave into another. A lift with four stops has four
approach and four leave arcs; riding from stop *i* to stop *j* is approach at *i*, leave at *j*.

**Rules**
- **A directed graph, not a multigraph.** Two doors between the same spaces are two element nodes.
- **An element joins two zones** (a lift, two or more). An element with one end is kept as a node with its one link
  and reported (`oneEnd`), so a data gap shows in every figure; one with both ends in one zone (`selfLoop`) or with
  more than two ends (`manyEnds`) is reported and left out.
- **Flats are ends, not passages.** A route may start or end at a flat, never pass through one. A flat's links are to
  its front doors only.
- **A front door joins its flat and the zone on its other side,** a common space, or the street when the flat opens onto
  it (reported `frontOnSite`; pending decision 4).
- **Out of scope, counted:** doors inside a flat, a flat's other doors, cupboard doors.

**Arc attributes:** id (`tail>head`), role, tail, head; an approach arc's use per robot type (§4); per robot type, the
part of the space it meets (§6).

## 4. Per robot type: where each check sits

For each robot type τ (C1–C7), every space node, element node and approach arc gets a use, from the `rr:Check`s in the
knowledge graph and τ's capabilities (00). A check counts when its feature's role (O2, the catalogue) is `passage`;
`flag` checks never count.

| Where | Counts for τ | Example |
|---|---|---|
| `space` node | its passage checks (`rr:space`): the floor | P1 width, M2 slope, D3 vestibule |
| element node | its non-directional passage checks (`rr:element`), and τ's capabilities | D1 width, P3 threshold, P4 step, S1 riser, S2 tread; doesn't climb (stairs, ramps no), can't call a lift (lifts) |
| `approach` arc | the element's directional passage checks approached from the arc's tail (`rr:approachedFrom`) | D5 push or pull, E2 card reader, L8 call button (once promoted, pending decision 1) |
| `front` element | nothing: a front door is the destination, the robot doesn't go through it (11-29). Its doorstep checks (E4, D2) are pending decision 2 | |
| `leave` arc, `site`, `flat` | always usable | |

**Capabilities are not checks.** The knowledge graph has stair checks only for the types that climb (C4–C7); that C1–C3
don't climb is a property of the type (00's `climbs_stairs`), and so is how a type calls a lift (`lift_access`: none,
buttons, API). Both are counted on the element node, with the cause `climbsStairs` or `liftAccess`.

**Unknown** (a check never measured) is counted twice: **reach** takes it as a pass, **certain reach** as a fail. The gap
is what the result rests on missing data for.

**Each use carries:** `ok`, `okCertain` (okCertain implies ok), `cause` (the failing checks and capabilities) and
`assumed` (the Unknown checks it passed on).

## 5. Results, per robot type

| Result | Meaning |
|---|---|
| `reach` | flats with a route from the site through usable nodes and arcs |
| `return` | flats with a route from the flat back to the site |
| `roundTrip` | reach and return: what a delivery needs |
| `oneWay` | reached with no way back: the robot gets in and is trapped |
| `roundTripCertain` | round trip with every Unknown check as a fail |
| `singlePointsOfFailure` | each element or space whose removal takes flats out of the round trip, with those flats |
| `depth` | per round-trip flat, the elements crossed there and back: the number of interactions |
| `fewestFixes` | per flat not in the round trip, the fewest failing elements and spaces to fix to open a route there, and them |

`fewestFixes` is a cheapest-route search where a failing node or arc costs 1 and a usable one 0; it names what to fix,
not how.

## 6. What the navigation graph adds

The access graph decides *whether*; the navigation graph (04c, 04d) shows the decision is physically possible.

| From the navigation graph | Used for |
|---|---|
| a **witness** for each element: a door node on the navigation graph, or the links of its stair | a data check. An element with none is reported (`noWitness`) and **kept**: the navigation graph covers the common parts only, so its modelling choices must not decide access |
| **space parts**, per robot type | a space a type can't cross whole (a pinch, a column, a step inside it) is split into the parts it can move between; each arc meets one part. **The one place geometry enters the access graph** |
| `metres` | per round-trip flat, the shortest way from the street to its front door on the navigation graph's usable links for the type; a flat the access graph reaches but the navigation graph can't is reported (`navigationDisagrees`) |

## 7. What the knowledge graph supplies, and its gaps today

Ontology v5 supplies zones, elements, `bot:adjacentElement` (the site beside the entrance doors included), roles,
`elt:frontDoor`, and an `rr:Check` per feature, element or space, and robot type, per side for a directional feature.

Gaps the build reports rather than guesses (2026-12-06):
- **Lifts, ramps and openings are not read yet** (v5 `reported: notRead`). A lift the navigation graph has is reported
  `notInKnowledgeGraph` (Building B).
- **Steps within one storey** get both ends in one space (`selfLoop` in 03): Building A's two flights into the Level 1
  corridor. Fix in 03 (`03_elements/stairs.py`, ontology TODO).
- **Spaces that meet with no element** are not recorded, so they can't be merged into one zone node yet.
- **Doors with no role** from 02a are taken as internal and reported (`noRole`).

## 8. Assumptions

1. Robots plan on this graph and steer along the navigation graph with their own sensors; obstacle recovery is 06's.
2. In the base state every door is in the condition its `access` records; locked, closed and broken states are 06's
   events, each switching off one element node.
3. Stairs and ramps are judged alike up and down until the robot catalogue publishes limits per direction.
4. A flat is reached at its doorstep; behind the front door is out of scope.
5. Unknown is reported both ways, never silently taken as a pass.
6. The common spaces are as good as 02c's zones on raw IFC (front-door precision 0.19–0.54 against the Swiss labels).

## 9. Pending decisions

1. Which directional features become `passage` (today all are `flag` or `doorstep`, so approach arcs never change a verdict).
2. Do a front door's doorstep checks (E4, D2) close it?
3. An `Entrance` door that opens onto a roof (Building A D1020, Level 5) is not the street. Reported `entranceAboveGround`.
4. Front doors that open straight onto the street (Building A F6, F7): linked to the site and reported (`frontOnSite`).

## 10. From the legacy graph

| Legacy | v4 |
|---|---|
| `street:<door>` node per entrance | one `site` zone node; each entrance an element node |
| `front:<door>` node | a `flat` zone node and a `front` element node |
| edges found where navigation links cross rooms | arcs from `bot:adjacentElement`; the navigation graph is a witness |
| `open` edges (seams, floor outside the rooms) and self-loops | gone: openings are elements, floor in no room goes to a space (02), spaces with nothing between them merge |
| lift edge between each two stops | one lift element node |
| one verdict per edge, from 04d's class network | per robot type on nodes and approach arcs, from 03's checks and 00's capabilities |
| `access.json`, per room into flats | dropped: the graph ends at the front door |
