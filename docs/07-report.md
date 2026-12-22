# 07 Report (certification)

Can each front door be served by each robot type, and does the service survive disruption? This step rates 06's
deliveries. It runs no robot and filters nothing itself.

```bash
python pipeline/07-certification/certification.py "<case>"     # after 06's deliveries.py
```

Reads the access graph (05), the knowledge graph (03), 02d's untested features, 02c's method, and 06's deliveries.
Writes `outputs/07-certification/<case>/certificate.json` and `report.md`.

## Per front door and robot type

| Part | Passes when |
|---|---|
| G1 (gate) | the type reaches a space from the site |
| G2 (gate) | the entrance step and every front door's position are known, not assumed |
| A, access | the flat is on the type's round trip in the access graph. Otherwise: the fewest failing elements to fix, with the cause. Score: the share of what is judged on the direct way that the type can use |
| B, delivery | 06's delivery alone passes, there and back |
| C, disruption | the same delivery survives every disruption that applies |

The building checks on the route (passed, failed, failures that close a route, unknown) are reported beside the
level as evidence. They are not scored again, because A already counts the failures that close a route.

## Levels per robot type

| Level | Name | Requires |
|---|---|---|
| none | Not assessed | no type has a way in |
| 0 | Not certified | fails G1, or B coverage below 100% |
| 1 | Served | G1; B coverage 100% |
| 2 | Resilient | Level 1; C coverage 100% |
| 3 | Verified | Level 2; G2; data completeness 100%; no feature awaiting a survey |

## The report

`report.md` has, in order: one line per robot type with its level; the pillar scores (coverage, median, worst door);
the matrix of front doors x robot types; the causes, ranked; the fixes, ranked by the front doors they would open; and
the evidence (assumptions, unknowns, features awaiting a survey).

A fix forces each failing node and approach arc with that element and feature usable, and counts the front doors the
type would then reach. Its wording is the check's `proposal` from the knowledge graph.
