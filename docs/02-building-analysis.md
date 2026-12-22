# 02 Building analysis

Decides what the building's elements and rooms are, from evidence in the model alone, before any graph is built.

```bash
python pipeline/02-building-analysis/run_building_analysis.py "<case>" --force
```

This runs, each as its own process: healing, data assets, 02a, 02b, 02c, 02d. A case stops at its first failing
step. Each case's key outputs are also copied to `outputs/__results__/building-analysis/<case>/` with a `run.json`
(when, which library versions, how each step ended). Across cases it keeps `index.json`, `feature-status.csv`
(case x feature status) and `input-coverage.csv` (case x input a check reads).

## 02a Element classification

`02a-element-classification/element_classification.py`, writes `elements.json`.

**Doors.** Each door gets a class:

| Class | Rule |
|---|---|
| entrance | one side is outdoors (no room, ground outside at the door's level) |
| fire escape | an outside door reached only from a stair core, or with ground a full storey below |
| internal | both sides are rooms |
| cupboard | the room behind it is too small to enter |
| not passable | no height, or too low |

The model's own flags (`IsExternal`, `FireExit`) win where they are set True. A door that opens onto nothing inside
(for example, high up a wall) is never an entrance. For each entrance, 02a measures the **step** from the floor
outside to the floor inside, from the slabs or paving outside. Each door also gets its **orientation**: which way each
leaf opens, from `OperationType` and the door's axes.

**Stairs** (`stair_classification.py`). Each stair is read from its treads and landings: straight run, quarter turn,
half turn, winding, spiral; the number of runs, risers and treads; open or closed risers.

## 02b Room classification

`02b-room-classification/room_classification.py`, writes `rooms.json`.

Each room is `circulation` or `room`. A room is circulation if it is long and narrow (compactness below a set value
and width under 2.2 m, but wider than 0.7 m), if a stair stands in it, if it is the landing a stair arrives at, or if
it joins several spaces with the outside.

## 02c Zone classification

`02c-zone-classification/zone_classification.py`, writes `zones.json`.

Groups rooms into **zones**: each flat, and the **common** parts. Common spaces are circulation rooms reachable from
an entrance without passing through a flat, plus stair cores. Rooms are joined through doors; the rest of each flat
is grown from its front door. Each flat gets its **front door**: the door between the flat and the common parts.

A model whose rooms carry labels (`Pset_SwissDwellings`) takes 02s (`02s-labelled-zones/labelled_zones.py`)
instead of 02b and 02c: circulation, flats and front doors are read from the labels.

## 02d Building checks

`02d-building-checks/building_checks.py`, writes `building-checks.json` and `building-checks-circulation.json`.

Checks the building against every feature with a handler (`handlers/<group>/`). Each check finds the elements it
applies to, measures them, and judges each against each robot type's limit from `robot-classes.json`.

| Status | Means |
|---|---|
| PASS | every element meets every robot type's limit |
| FAIL | at least one element fails a robot type; each failure has a **proposal** ("make clear width 0.67 m, now 0.53 m") |
| WARN | measured, with a weaker input |
| BLOCKED | the input is not in the model (a card reader, a floor finish): it needs a survey |
| N/A | nothing to check (no lift, no ramp) |

Each check also lists the **inputs** it needs and how many elements have each, so missing data shows as coverage,
not as a pass. Handler groups: horizontal movement (doors, widths, thresholds, turning, headroom), vertical movement
(stairs, ramps, lifts), entrances and access, surfaces and finishes, services.
