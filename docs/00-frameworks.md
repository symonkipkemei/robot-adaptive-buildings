# 00 Frameworks

What every step checks, the thresholds, and the scores. Four frameworks, each held as data. Every step reads them
through [`pipeline/frameworks.py`](../pipeline/frameworks.py), so a change in one place reaches the whole pipeline.

| Framework | File | Holds |
|---|---|---|
| Robot (O1) | `pipeline/00-frameworks/robot/robot-catalogue.json`, `robot_classes.py` | the robot types C1-C7 and the probe |
| Building (O2) | `pipeline/00-frameworks/building/building-features-catalogue.json` | the building features: threshold, fit rule, role |
| Network (O3) | `pipeline/00-frameworks/network/network.json` | simulation settings, success thresholds, disruptions N1-N5 |
| Certification (O4) | `pipeline/00-frameworks/certification/certification.json` | gate, pillars, scores, levels |

## Robot types

```bash
python pipeline/00-frameworks/robot/robot_classes.py
```

Reads the robot catalogue (184 published robots, each tagged with its type) and the building features catalogue.
Writes `outputs/00-frameworks/robot/robot-classes.json`.

How each value is set:

| Value | Rule |
|---|---|
| width, depth | median of the type's robots that publish it (C2: a published reference envelope) |
| max_step | wheeled types: 20 mm (a published robot threshold limit); climbing types: the type's minimum |
| max_riser | climbing types: median of the type's published steps; wheeled: 0 |
| speed | type median; C3-C7: 1.0 m/s, unsourced and marked so |
| climbs_stairs, lift_access, door_access | the type's definition |
| turning_diameter | from the footprint: sqrt(width² + depth²) |

Sizes use the median. Steps use the minimum, because the weakest robot is the safe bound.

Each type also carries one entry per feature: its **limit**, the **basis** and the **source**. The limit is built
from the feature's fit rule and the type's values. Where the type has no value, a published standard's value stands
in (basis `standard`). Other bases: `robot`, `n/a` (a stair for a type that does not climb), `unknown` (no value
anywhere: the check stays untested), `missing` (the feature has no fit rule yet).

The probe is not a robot. It has no body and generous limits. Its graph shows every walkable place, and later steps
explain a robot's failures against it.

## Building features

`building-features-catalogue.json` lists every feature with its id, group, threshold, fit rule and **role**:

- `passage`: a failure closes the way for the robot type (D1 door width, P3 threshold, S1 riser ...).
- `doorstep`: a failure matters only at the front door being delivered to (E4, D2: room to wait in front of it).
- `flag`: reported, never closes anything.

Edit a feature's role or threshold in this file, then rerun `robot_classes.py`. 04d's class network, the access
graph, the simulation and the report follow.

## Network

`network.json` sets the simulation step (0.1 s), the time limit, people, the lift (capacity, speed, door time), and
how robots learn of changes (fleet or onboard). It sets when a delivery fails:

- LATE: over `late_factor` times the undisturbed time and `late_grace` seconds late;
- STUCK: over `max_wait` seconds waiting;
- WASTED: over `max_wasted` metres further.

It defines the disruptions N1-N5 (see [06-simulation.md](06-simulation.md)).

## Certification

`certification.json` sets the gate (G1 a way in, G2 enough evidence), the pillars A, B and C, and the levels. See
[07-report.md](07-report.md).
