"""Step 02d: check the building against every feature of the O2 framework, on the building alone.

Each building feature has a check (handlers/, one module per framework group) that measures the building's
elements and judges them against each robot class's limit: O2's fit rule applied to the class's own values, read from
step 00's robot-classes.json. Nothing else is judged: compliance with published standards was removed (2026-11-15),
to come back through the robot classes. A feature O2 gives no fit rule yet reports NO FIT RULE, with what its check
found kept as information. A resolver proposes what would make each failing element fit: a change to the building or
to the model's data. Nothing is ever written back to the IFC. Network features (O2's evaluation network: routes and
I2 and I3, which O3's disruptions test; and the network itself, which O3's disruptions are) are not building checks and are checked apart.

Two scopes, each its own file (context.py says what each limits):
    building      building-checks.json               every room, door and element
    circulation   building-checks-circulation.json   the circulation rooms and what is in them or opens onto them
The circulation run reuses the building run's model reads and meshes, so it adds only the checks' own time.

Statuses (handlers/base.py): PASS, FAIL (an element misses a class's limit), NO FIT RULE, WARN (part untested), BLOCKED (an input is missing: IFC data, a robot parameter, or the feature is
operational), N/A (the building has none of it), ERROR (a code fault).

Reads 01's IFC, 01's spaces.json and inventory.json, 06a-06c's outputs, 00's robot-classes.json and the
features catalogue. Writes outputs/<case>/building-checks.json and building-checks-circulation.json.

    python building_checks.py [model.ifc ...]    # default: every IFC 04 wrote
"""

import json
import sys
import time
import warnings
from collections import Counter
from datetime import date
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))

from context import IFCS, SCOPES, SPACES, Context  # noqa: E402
from orchestrator import RULES, run                 # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))   # pipeline/: pipeline_outputs
from pipeline_outputs import outputs  # noqa: E402

OUTPUTS = outputs("02-building-analysis/02d-building-checks")
# Buffering a degenerate sliver (a zero-area face) makes GEOS divide by zero; the result is still correct.
warnings.filterwarnings("ignore", category=RuntimeWarning, module="shapely")


def file_name(scope):
    return "building-checks.json" if scope == "building" else f"building-checks-{scope}.json"


def shapes(ctx, checks):
    """{"#123": {storey, rings}}: the plan outline of every IFC element a check judged or named (a stair flight, a
    stair, a curtain wall), so the notebooks can draw it beside the rooms and doors 05 holds. A stair has no body of
    its own: its flights' outlines stand in for it."""
    from shapely.ops import unary_union
    from utils import geometry as g
    ids = {e.split("/")[0] for c in checks for e in c.get("counts", {}).get("elements", []) + [f["element"] or "" for f in c["findings"]]
           if e.startswith("#")}
    flights = {f["id"]: f for f in ctx.flights}
    stairs = {s["id"]: s for s in ctx.stairs}
    out = {}
    for eid in sorted(ids):
        if eid in flights:
            plan, storey = flights[eid]["footprint"], flights[eid]["storey"]
        elif eid in stairs and stairs[eid]["flights"]:
            plan, storey = unary_union([f["footprint"] for f in stairs[eid]["flights"]]), stairs[eid]["storey"]
        elif (m := ctx.mesh(ctx.ifc.by_id(int(eid[1:])))) is not None:
            plan, storey = g.footprint(*m), ctx._storey_of(float(m[0][:, 2].min()))
        else:
            continue
        plan = plan.simplify(0.02)
        rings = [[[round(x, 3), round(y, 3)] for x, y in p.exterior.coords] for p in getattr(plan, "geoms", [plan])
                 if p.geom_type == "Polygon" and not p.is_empty]
        if rings:
            out[eid] = dict(storey=storey, rings=rings)
    return out


def check_case(ifc_path, out=OUTPUTS):
    """Every scope's result for one case, each written to its own file; returns them in SCOPES order."""
    case = ifc_path.stem
    whole = Context(case, ifc_path)
    results = []
    for scope in SCOPES:
        ctx = whole if scope == "building" else whole.scoped(scope)
        started = time.time()
        checks = run(ctx)
        result = dict(case=case, ifc=ifc_path.name, scope=scope, date=date.today().isoformat(),
                      rules=json.load(open(RULES))["version"], seconds=round(time.time() - started, 1),
                      rooms=len(ctx.rooms), doors=len(ctx.doors),
                      classes=sorted(ctx.robots), statuses=dict(Counter(c["status"] for c in checks)), checks=checks,
                      shapes=shapes(ctx, checks))
        (out / case).mkdir(parents=True, exist_ok=True)
        json.dump(result, open(out / case / file_name(scope), "w"), indent=1, default=str, ensure_ascii=False)
        results.append(result)
    return results


if __name__ == "__main__":
    paths = [Path(p) for p in sys.argv[1:]] or sorted(IFCS.glob("*.ifc"))
    if not paths:
        sys.exit(f"No IFC in {IFCS}: run 04 heal_data.py first, or name the IFC.")
    for path in paths:
        if not (SPACES / path.stem / "spatial" / "spaces.json").exists():
            sys.exit(f"No 05 spaces.json for {path.stem}: run 05 export_assets.py on it first.")
        for result in check_case(path):
            print(f"{result['case']} ({result['scope']}: {result['rooms']} rooms, {result['doors']} doors): "
                  f"{result['statuses']} in {result['seconds']} s")
            for c in result["checks"]:
                print(f"  {c['id']:4s} {c['status']:8s} {c['summary'][:110]}")
