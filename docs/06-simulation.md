# 06 Simulation

Robots delivering over time while the building changes and other agents get in the way. The access graph says whether
a type can reach a flat. This step says whether it still arrives, how late, and why not.

```bash
python pipeline/06-simulation/deliveries.py "<case>"     # every type to every front door, alone and under N1-N5
python pipeline/06-simulation/dynamics.py                # the scripted scenarios, on the synthetic building
python pipeline/06-simulation/dynamics.py SC03 SC04      # some of them
```

## Deliveries

`deliveries.py` sends one robot of each type to each front door and back:

- **B**: alone, undisturbed.
- **C**: the same delivery under each disruption that applies to its route:

| Disruption | What happens |
|---|---|
| N1 | each door, stair and entrance on the route closed in turn |
| N2 | the lift out of service |
| N3 | a person in the way |
| N4 | a robot of the same type coming the other way |
| N5 | the last corridor door closed for 60 s |

A delivery runs only to a front door on the access graph's round trip. Otherwise it is `NO_ROUTE`, and the reason is
the access graph's fewest fixes. Writes `deliveries.json` (results) and `delivery-runs.json` (the traces).

## How the simulation works

- **The building** is the three graphs joined by id: the navigation graph for motion, the knowledge graph for what
  each link belongs to, the robot types for limits.
- **Planning** uses 04d's class network plus what the robot knows: a locked door is closed to everyone, a closed door
  to "open only" types (others open it in 4 s), a closed stair to everyone. An obstacle narrows the links beside it.
- **The access graph's verdicts** close the links of every element it closes for a type, one-sided where an approach
  arc fails.
- **Two legs**: there (to the hand-over) and back (to the street).
- **Information**: a fleet manager tells every robot at once, or a robot sees a change within 3 m (onboard).
- **Other agents**: links too narrow for two bodies form single-file stretches. A robot enters one only if it is
  empty or everyone in it goes the same way. A standoff ends with one robot pulling over.
- **People** walk on the probe's graph. A robot slows within 2 m of one and gives way.
- **Lifts**: only types with lift access may call one. The car runs first come, first served.
- **Turning**: a robot turns round only where the clearance takes its turning circle. Otherwise it fails `NO_TURN`.
- **Outcomes**: PASS, or FAIL with a mode: NO_ROUTE, NO_TURN, TIMEOUT, COLLISION, NEAR_MISS, LATE, WASTED, STUCK.
- **Not modelled**: turning at corners for long bodies, battery.

## Scenarios

`scenarios.json` holds 19 scripted scenarios on the synthetic building, each with its expected outcome: a core
closed, a door closed for a time, a locked entrance, head-on meetings at a pinch, a cart in the corridor, people,
lifts in and out of service, and a fleet of seven robots over ten seeds. `dynamics.py` runs them and judges each
against its expected outcome. Writes `results.json`, `fleet.csv` and `traces.json`.
