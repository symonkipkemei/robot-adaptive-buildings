# Step 03 knowledge graph: the ontology structure

*Draft v3, 2026-12-05. Step 03 becomes an RDF knowledge graph on BOT plus project-specific terms, **prototyped first as an
LPG** in networkx. v2 simplified it to three prefixes and three robot-readiness terms; v3 checks the elements and
spaces against all 49 features (walls, furnishings, materials, space use) and lets a check point at a space.
**v4 (2026-12-06) makes the checks directed:** a feature whose answer depends on the side the robot comes from is
checked once per side, so the access graph can have one-way arcs (§3, "Directional"). **v5 (2026-12-06) adds
`elt:Opening`, fixes where a stair's ends land, and says what floor in no space becomes** (§2).*

*Every node, attribute and edge, with its type, unit, meaning and an example: [`ontology-schema.jsonc`](ontology-schema.jsonc).*

*Built from 00's
[`building-features-catalogue.json`](../../00-frameworks/building/building-features-catalogue.json) (49 features) and
[`robot-classes.json`](../../00-frameworks/robot/robot_classes.py) (7 robot types, with its
[schema](../../00-frameworks/robot/model/robot-classes.schema.json)). BOT term names are from memory: check them against
https://w3id.org/bot before writing the `.ttl`.*

---

## The principle

> **Elements** (and spaces) provide the object and its measured value. A **feature** defines which parameter is checked
> and the rule for checking it. A **robot type** provides the abilities and limits the rule turns into a threshold.
> A **check** records the outcome for that element, feature and robot type.

```
  WHERE?  bot:          WHAT IS THERE?  elt:        WHO CAN DO WHAT?  rr:

  Site                  Door                        RobotType   C1 … C7     (shared, written once)
  Building              Stair                       Feature     D1 … V6     (shared, written once)
   └ Storey             Lift                        Check       per building, generated
      └ Space           Ramp
   Zone (flat, common)  Wall
                        Fixture, Furniture
```

---

### Nodes hold data, edges hold meaning

Only nodes carry attributes. An edge carries one thing, its type: the name of the relationship.

```python
G.add_edge("check 2", "D101", type="element")                   # ✔ just the relationship
G.add_edge("check 2", "D101", type="element", verdict="Fail")   # ✘ not allowed here
```

This is a choice, not a limit of LPGs. An LPG allows attributes on edges, and today's step 03 uses them (`verdict`,
`fails`, `proposals` on `measures`). They are given up so the graph stays one step from RDF, where an edge can't carry
attributes at all. When a relationship needs data of its own, it becomes a node:

| Today (data on an edge) | Here |
|---|---|
| `measures` with `verdict`, `fails`, `proposals` | a `rr:Check` node, linked by plain edges to its feature, element, space and robot type |
| `joins` with `end = lower / upper` | two edge types, `lowerStorey` and `upperStorey`: the attribute moves into the edge's name |
| `measures.at`: the room a door was measured from | a `rr:space` edge: the attribute becomes a link to a real node |

Boxes hold data, arrows hold meaning.

---

## 1. `bot:`: the places (BOT, reused as it is)

| Term | Plain meaning | From |
|---|---|---|
| `bot:Site` | the street outside; every route starts here | – |
| `bot:Building` | the building. `name` | – |
| `bot:Storey` | one floor (a level). `name` · `floorLevel` (median of its spaces' z) | 01 |
| `bot:Space` | one room or circulation space. Described on three independent axes, below. A **space part** is a `bot:Space` with `rr:partOf` (the space it is cut from): the part of a room at another floor height, behind a flight of steps inside it (Building A's raised east end of the corridor R32, `R32-raised`, 2026-12-07). Revit draws it as the room; a route goes room → stair → part → door, never through a wall | 01, 02b, 02c; parts 03 |
| `bot:Zone` | a group of spaces. `rr:zoneType` (`Flat` or `CommonParts`) · `area` | 02c |

New terms can't be added to `bot:`, because it is BOT's published vocabulary. Types such as Circulation or Flat are
attributes under the project prefix.

**A space on three axes**, independent of each other:

| Axis | Attribute | Values | Used by |
|---|---|---|---|
| do you move through it or stay in it? | `rr:spaceType` | `Room` · `Circulation` (closed list) | the access graph, general rules; 02b decides it from shape |
| what is it for? | `rr:use` | Corridor · Vestibule · LiftLobby · StairCore · Lobby · ParcelRoom · RobotStation · Balcony · Hall · Bedroom · Kitchen · Unassigned (floor in no room, a data defect)… (open list) | specific features: D3 Vestibule, L3 and I3 LiftLobby, V1 ParcelRoom, V2 RobotStation |
| whose is it? | the `bot:Zone` that holds it | Flat · CommonParts | front doors; where the access graph starts and ends |

A vestibule is Circulation + Vestibule + CommonParts; a parcel room Room + ParcelRoom + CommonParts; a flat's hall
Circulation + Hall + Flat.

**Other space attributes:** `name` · `area` · `width` · `height` (floor to ceiling, P5 headroom) · `floorFinish` (Tile, Carpet, Timber, Concrete…: F1–F5 friction,
grout, reflectivity, dark floors; F5 transitions show as two adjacent spaces with different finishes) · `floorSlope`
(M2) · later, from survey: `headroom` (P5), `lightLevel` (V6), `wirelessCoverage` (V3), `positioning` (V4).

| Edge | From → to | Plain meaning |
|---|---|---|
| `bot:hasStorey` | Building → Storey | the building has this floor |
| `bot:hasSpace` | Storey → Space, Zone → Space | this floor or zone holds this space |
| `bot:containsZone` | Building → Zone | the building holds this flat or the common parts |
| `bot:adjacentElement` | Site or Space → element | this element is on the zone's boundary. A door or opening adjacent to two zones joins them: this is the connectivity the access graph is built from. The site is adjacent to each entrance door (`bot:Site` is a `bot:Zone`) |
| `bot:containsElement` | Storey → element | this element is on this floor |

## 2. `elt:`: the objects (ours, each a kind of `bot:Element`)

| Term | Attributes (measured or read; SI units) |
|---|---|
| `elt:Door` | `role` (Entrance, FireEscape, UnitFrontDoor, **LiftDoor**, Internal, Cupboard) · `clearWidth` · `overallWidth` · `height` · `operation` (SwingLeft, SwingRight, SlideLeft, SlideRight, RollsUp, OpensForward (a double door: both leaves swing forward, into `opensInto`)…) · `external` · `threshold` · `step` · `material` (Glass for W1) · `access` (Free, PushButton, AccessReader, API, Locked: E2, E3; the side it is met from is the edge `elt:accessFrom`) |
| `elt:Stair` | `stairType` · `riserType` (Open, Closed: S5) · `riserHeight` · `treadLength` · `runs` · `treads` · `totalRise` · `width` · `landingStep` · `landingDepth` (S4, S3) (per-flight values kept as the worst flight's, for now) |
| `elt:Lift` | `carWidth` · `carDepth` (L4) · `landingGap` (L5) · `callButtonHeight` · `carButtonHeight` (L8) · `hasAPI` (L7) · `speed` · `doorTime` · `ratedLoad` (simulation: calling, waiting, how many fit) |
| `elt:Ramp` | `slope` · `rise` · `width` |
| **`elt:Opening`** | a hole in a wall with no door in it, reaching the floor: an archway, a doorless doorway (IFC: an `IfcOpeningElement` that no door or window fills). `width` (D1) · `height` (P6) · `sill` (its bottom edge above the floor: a passage only at 0). Adjacent to the two zones it joins, like a door |
| **`elt:Wall`** | `kind` (Wall · Partition · CurtainWall) · `material` (Glass, Concrete, Plaster…: W1 transparency) · `finish` (Mirror, Polished, Paint…: W2 reflection) |
| **`elt:Fixture`** | fixed, part of the building: built-in cabinets, lockers, radiators, wall shelves, fixed benches. `kind` · `height` (underside, for P9 overhangs) · `projection` (how far it sticks out). Narrows the free floor for good, so the navigation graph goes around it and clearance checks can fail on it |
| **`elt:Furniture`** | movable, how the building is used: tables, chairs, planters, trolleys. `kind` · `height`. Not part of the navigation graph; its checks (P8) stay flags, and it enters the simulation as an obstacle scenario |
| every element and space | `globalId` (IFC GlobalId) · `name` · `x`, `y`, `z` |

| Edge | From → to |
|---|---|
| `elt:lowerStorey`, `elt:upperStorey` | Stair, Ramp → Storey: the floor it starts on and the floor it arrives at (the same storey for a stair or ramp within one floor). A stair stays one element, flights and landings included; it is `bot:adjacentElement` only of the space its foot lands in and the space its head lands in, never of a space it only borders |
| `elt:servesStorey` | Lift → Storey: one edge per stop |
| `elt:landingDoor` | Lift → Door: its door on each floor (role LiftDoor). Per-landing features attach here: L3 space in front, L5 gap, L8 call button |
| `elt:frontDoor` | Zone (flat) → Door |
| `elt:opensInto` | Door → Space or Site: the zone the leaf swings into, the pull side (D2, D4, D5, S7) |
| `elt:accessFrom` | Door → Space or Site: the side its `access` is met from (E2, E3). None when `access` is Free; one for the usual case, controlled from one side with free exit from the other; two when controlled from both |

**Material and finish** are attributes, not elements: glazing is a door's or a wall's `material`, a mirror is a wall's
`finish`, a floor's surface is its space's `floorFinish`. Values come from short fixed lists so checks can test them.

**Where no element separates** (v5). Two spaces that meet with no wall and no opening are both kept; the access graph
treats them as one place. Floor in no space: step 02 adds a sliver to the space it shares most boundary with, and
paving at an entrance to the site; a larger piece a robot can cross becomes a space with `use: Unassigned`, reported as
a data defect. Nothing else about it is labelled.

*Check the LBD group's BEO (Building Element Ontology) before fixing these names: it may already define door, stair and lift.*

## 3. `rr:`: robot readiness (ours: three terms)

### `rr:RobotType`: what a robot can do (7, shared)

From 00's `robot-classes.json`.

| Group | Attributes |
|---|---|
| Body | `width` · `depth` · `height` · `turningDiameter` · `turnRadius` |
| Load and speed | `payload` · `speed` |
| Mobility limits | `maxStep` · `maxRiser` · `minTread` · `maxSlope` · `maxGap` · `climbsStairs` |
| Abilities | `doorAccess` · `liftAccess` (which mechanisms it can operate) · `findsDestination` · `detectsGlass` · `pushForce` |
| Catalogue | `label` · `robotsOfType` · `sources` (where each value comes from) |

### `rr:Feature`: what is checked, and the rule (49, shared)

From 00's `building-features-catalogue.json`. These are building attributes only: no outcomes, hazards or abstractions.

| Group | Attributes |
|---|---|
| Identity | `id` (P3) · `parameter` (label) · `why` · `origin` |
| Grouping | `group` (Level change) · `subgroup` (Steps and thresholds): O2's headings, by name, in place of its section number |
| What is compared | `elementAttribute` (`elt:Door.threshold`) · `spaceAttribute` (`bot:Space.width`) · `robotAttribute` (`maxStep`, `width`, `doorAccess`…) |
| The rule | `checkKind` (measure: a number against a limit; ability: yes or no) · `effect` (passage, doorstep, flag) · `directional` (true, false) · `op` (<=, >=, or in: an access type in an allowed list) · `unit` |
| Thresholds | `threshold` (PP, RFA, ADA values) · `thresholdSources` |
| Data | `dataSource` (ifcProperty 3, ifcGeometry 26, pipeline 2, survey 18) |

The three `…Attribute` attributes say what a check compares: the building's side (an element's attribute, a space's,
or both) against the robot's. P3 compares `elt:Door.threshold`, and the floor beside it (`bot:Space.z`), with `maxStep`;
D1 compares `elt:Door.clearWidth` with `width`; P1 compares `bot:Space.width` with `width`. They replace the catalogue's
`anchor` and `fit.from`, and `needs`, which is dropped. They are attributes, not edges: they name an attribute, not a node.
Some features measure what no node stores yet (D2, E4: clear space at a door, worked out by the pipeline): those get a new
space attribute in the review, or none, with `dataSource: pipeline`. 18 features have no `robotAttribute` yet (no fit rule).
`dataSource` renames the catalogue's `ifc_status` (measured → ifcProperty, derivable → ifcGeometry, not_in_ifc → survey).

`effect` says what a failing check does to reach: `passage` (crossing the element), `doorstep` (waiting in front of it, as at a
front door) or `flag` (reported, no effect on reach yet).

**Directional** (v4, 2026-12-06). A door's swing never changes, but the side a robot comes from does, and with it whether the
robot pushes or pulls, how much room it needs to open the door, and which mechanism it meets (card in, button out).
`directional` says whether a feature's answer depends on that:

| `directional` | Meaning | Checks | Features |
|---|---|---|---|
| `false` | the same answer from either side | one per element or space and robot type | the other 39, among them D1 width, P3 threshold, P6 height, D7 closing time, D3 vestibule, S1–S7 stairs, M1 ramp, L3, L4, L5, L7, and every space and route feature |
| `true` | depends on the side the robot comes from | one per side (each zone adjacent to the element), with `rr:approachedFrom` | D2 clear floor (larger on the pull side), D4 latch clearance (pull side only), D5 operation, D6 opening force (pushing uses `pushForce`, pulling needs a grip), E2 access control, E3 locked, E4 space outside a unit door, P2 turning space, L8 the landing call button, V5 unit number |

Whether the robot pushes or pulls is worked out, not stored: Pull when the check was approached from the door's
`opensInto` space, Push otherwise (Slide or Automatic from `operation`). 02d uses it to judge D4, D5 and D6, and says
it in the check's `expected` ("pull: needs a gripper"). A door's nature is `operation` (how it moves)
plus `opensInto` (the pull side): SwingRight into R4 says enough without vectors. The exact geometry stays in the IFC
and in 02a, which works out D2, D4 and S7. The measured value from each side (the clear floor for D2, the latch
clearance for D4) is the `value` of that side's check: it is not stored again on the door.

**Access and its side.** `access` says what the mechanism is; the edge `elt:accessFrom` says which side it is met
from. They are independent of the swing: a building entrance usually swings out to the street and is carded from the
street (the same side), a flat's front door usually swings into the flat and is locked from the corridor (opposite
sides). Exit doors must open from inside without a key or card, so the usual door is controlled from one side and free
from the other: one `accessFrom` edge. E2 and E3 judge access only from an `accessFrom` side; from the other side they
pass.

This replaces v3's rule, one check from both sides that fails if either side fails. That rule closed a one-way door
(free exit, card in) in both directions; v4 lets the access graph keep it open in the one direction that works.
Stairs and ramps stay non-directional for now: going up and coming down differ for most robots, but the catalogue publishes one
`maxSlope` and one `maxRiser`, so there is nothing yet to judge them by direction. L8 covers two buttons: the landing
call button is directional (pressed where the robot boards), the car buttons are not; the catalogue splits them later.

### `rr:Check`: the outcome (per building, generated)

One per feature × what it checks × robot type. What it checks is an element, a space, or both:

| A check is about | Edges | Examples |
|---|---|---|
| an element | `rr:element` | D1 door width, P3 threshold, S1 riser, M1 ramp slope, L4 lift car |
| a space | `rr:space` | P1 corridor width, M2 floor slope, P5 headroom, D3 vestibule, V1 parcel room |
| an element approached from one side | `rr:element` + `rr:approachedFrom` | the directional features: D2 and P2 floor space at a door · E2, E3, D5 and D6 the door from one side · E4 the space outside a unit door · L8 the call button from the lobby |

| Attributes | Plain meaning |
|---|---|
| `verdict` | `Pass`, `Fail` or `Unknown` |
| `value` | what was measured |
| `expected` | the threshold used, with its source (from 00) |
| `proposal` | the change that would fix a failure (text) |

| Edge | From → to | |
|---|---|---|
| `rr:feature` | Check → Feature | always |
| `rr:robotType` | Check → RobotType | always |
| `rr:element` | Check → element | when it is about an element |
| `rr:space` | Check → Space | when it is about a space |
| `rr:approachedFrom` | Check → Space or Site | when its feature is directional: the side the robot comes from |

At least one of `rr:element` and `rr:space` is always there. `rr:approachedFrom` is there exactly when the feature is
directional.

**Unknown means missing.** A value never measured isn't written as 0 or as a pass. Its check is `Unknown`, or has no value.

### Shared value lists

| List | Values |
|---|---|
| Verdict | Pass · Fail · Unknown |
| Effect | passage · doorstep · flag |
| Directional | true · false |
| Push or pull (worked out for a door check, never stored) | Push · Pull · Slide · Automatic |
| Door access (E2, E3), met from `elt:accessFrom` | Free · PushButton · AccessReader · API · Locked |
| Mechanism (values of D5, L7, L8 and of `doorAccess`, `liftAccess`) | None · ManualDoor · Button · Credential · API |

---

## 4. Today's step 03, mapped

| Today | Becomes |
|---|---|
| node types building, outside, storey, room, zone | `bot:Building`, `bot:Site`, `bot:Storey`, `bot:Space`, `bot:Zone` |
| node types door, stair | `elt:Door`, `elt:Stair` |
| `class` (robot type) and `feature` nodes copied into every building | `rr:RobotType`, `rr:Feature` in one shared file |
| `measures` edge with nested `verdict`, `fails`, `proposals`, `at` | one `rr:Check` per feature × element × robot type, and per side for directional features; `at` becomes a `rr:approachedFrom` edge |
| `stops` edge | not stored: it is a query (every Fail check for this robot type on this element) |
| `joins` with `end = lower / upper` | `elt:lowerStorey`, `elt:upperStorey` |
| `connects` door → room / outside | `bot:adjacentElement` space → door |
| `hasStorey`, `hasSpace`, `containsSpace`, `onStorey`, `inSpace`, `frontDoor` | `bot:hasStorey`, `bot:hasSpace`, `bot:hasSpace`, `bot:containsElement`, `bot:adjacentElement`, `elt:frontDoor` |

## 5. What stays out

- **Geometry:** footprints, the medial axis, clearances along a route. These stay in the IFC and the navigation graph (04).
- **Access-graph results** (step 05): which edges each robot type can use, space parts, front doors reached, single points
  of failure. They are worked out *from* this graph, not stored in it.
- **Simulation results** (06): may be written back later.

## 6. Prototype as an LPG first

| Rule | In the LPG prototype |
|---|---|
| Same names | node `type` = the term (`bot:Space`, `elt:Door`, `rr:Check`); edge `type` = the property (`bot:hasSpace`) |
| Edges carry no attributes | anything with attributes is a node: here only `rr:Check` (see "Nodes hold data, edges hold meaning") |
| Shared terms kept apart | robot types and features come from 00's two JSON files, not copied into each building |
| Unknown means missing | an unmeasured value is left out, never set to 0 or a pass |
| Stable ids | every element and space carries its IFC GlobalId |
| Schema checked | a small validator checks every node and edge against this file |

The later RDF export is then one loop: each node becomes `<id> a <type>`, each attribute a literal triple, each edge a triple.

---

## Later

- RDF export to Turtle; check BOT and BEO names; choose the `rr:` and building namespaces (no client or project names)
- IFCtoLBD as a source for `bot:` and `elt:`; IDS for what a robot-ready IFC must contain; a property set written back to IFC
- Alignment with IndoorGML and IEEE 1872 (CORA); the full literature check
- Filling the flag features' terms: `elt:Wall`, `elt:Fixture`, `elt:Furniture`, `floorFinish`, `use` beyond Vestibule, the survey
  attributes (only passage and doorstep features affect reach now: for those, v1 needs only `use: Vestibule`, `floorSlope`
  and steps within a floor)
- `elt:Railing` for P7 unguarded edges; steps within a floor (P4) as an element or a space attribute
- `elt:StairFlight` and `elt:Landing` (IFC `IfcStairFlight`), so S1–S6 are judged per flight, not on the worst one
- A triple store for queries across buildings; writing simulation results back
- D2 and E4 measure the same thing at a front door (room to wait outside it; D2 counts only at a destination). Consider
  merging them in O2: E4 for front doors, D2 narrowed to room to pass through a door
- The flag features' missing terms (audit of the 49 features, 2026-12-05). D3 needs nothing new: the gap between its two
  doors comes from their `x, y`, the swing from `overallWidth` and `opensInto`.

  | Feature | Missing | Source |
  |---|---|---|
  | W3 long corridors | `bot:Space.length` (long side of the outline) | IFC geometry |
  | P2 turning space | `elt:Door.turningDiameter` (largest clear circle beside it) | pipeline |
  | D4 latch clearance | `elt:Door.latchClearance` | IFC geometry |
  | D5 door operation | `elt:Door.actuation` (Manual, Automatic, AutomaticAPI): what drives it, beside `operation` | survey |
  | D6 opening force | `elt:Door.openingForce` (N) | survey |
  | D7 closing time | `elt:Door.closingTime` (s) | survey |
  | V5 unit number | `elt:Door.unitSign` (yes or no) | survey |
  | S7 door over a landing | edge `elt:swingsOver`: Door → Stair | pipeline |
  | P7 unguarded edges | `bot:Space.unguardedEdge` (yes or no), or `elt:Railing` | IFC geometry |
  | F2 grout | `bot:Space.jointWidth` (mm) | survey |
  | F4 gratings, drains | Fixture kinds Grating, Drain, and a `gap` | survey |
  | V3 wireless | `bot:Space.wifiCoverage` | survey |
  | V6 lighting | `bot:Space.lightLevel` (lux) | survey |

## Open questions

1. **Where mechanisms come from.** The IFC rarely records card readers or exit buttons (E2, E3 and L8 are BLOCKED on Building A).
2. **The 6 unjudged features.** The catalogue has 49, and 02d judges 43. The 6 are kept, with no checks.
3. **Check volume.** One per feature × element or space × robot type is about 7 × 1,121 ≈ 8,000 checks on Building A. Fine for networkx and rdflib.
