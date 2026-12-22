"""Check the pipeline's results on the synthetic building against the answers written before it ran.

    expected.json (01)       ─┐
    02a elements.json        ─┤
    02d building-checks      ─┼──>  per edge case and class: expected, found, ok / WRONG / not run yet
    05 access-graph.v4.json  ─┤     (route cases about a flat: does the type get there and back)
    04c graph + 04d network  ─┘     (route cases about a room: a door inside a flat, a shaft in no zone)

A WRONG line is either a pipeline bug or a wrong expectation: read the finding before changing either. A case that
needs a step not yet run (05, or 04c and 04d, for the route cases) shows "not run yet", not a pass.

Each route case goes to the graph that answers it. A flat's (EC09, EC10): 05's round trip for the flat the room is in
(03's v5 zones). A room's the access graph has no node for (EC01r: a room behind a door inside a flat, which 05 leaves
out; EC12: a shaft in no zone): a search from the street over the navigation graph's links 04d marks usable for the
type, written here so that step 01's check reads outputs, not 06's code.

    python check_expected.py      # exits 1 if anything is WRONG
"""

import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))   # pipeline/: pipeline_outputs
from pipeline_outputs import outputs  # noqa: E402
from synthetic_building import CASE, OUT  # noqa: E402

CHECKS = outputs("02-building-analysis/02d-building-checks") / CASE / "building-checks.json"
ELEMENTS = outputs("02-building-analysis/02a-element-classification") / CASE / "elements.json"
KNOWLEDGE = outputs("03-knowledge-graph") / CASE / "knowledge-graph.v5.json"
NAVIGATION = outputs("04-navigation-graph/04c-connect") / CASE / "graphs" / "building.json"
NETWORK = outputs("04-navigation-graph/04d-classify") / CASE / "class-network.json"
ACCESS = outputs("05-access-graph") / CASE / "access-graph.v4.json"
FLAT_CASES = {"EC09", "EC10"}


def load(path):
    if not path.exists():
        return None
    return json.loads(path.read_text())


def failing(checks, feature, elements, runs):
    """{class short name} that 02d's feature fails on any of these elements (a stair's runs count as the stair)."""
    want = set(elements) | {r for e in elements for r in runs.get(e, [])}
    check = next(c for c in checks["checks"] if c["id"] == feature)
    return {f["against"].split(".")[1].upper() for f in check["findings"]
            if f["verdict"] == "fail" and f["element"] and f["element"].split("/")[0] in want}


def checked(checks, feature):
    """True if 02d has a check for the feature (a feature pruned from the catalogue has none)."""
    return any(c["id"] == feature for c in checks["checks"])


def compare(case_id, label, expect, found):
    """Lines comparing {class: pass|fail} with the set of classes found failing."""
    wrong = [c for c, v in expect.items() if v in ("pass", "fail") and (v == "fail") != (c in found)]
    status = "WRONG" if wrong else "ok"
    exp_fail = sorted(c for c, v in expect.items() if v == "fail")
    line = f"{status:5}  {case_id}  {label}: expected fail {exp_fail or 'none'}, found {sorted(found) or 'none'}"
    return status, line + (f"  <- {wrong}" if wrong else "")


def flat_of(kg):
    """{room: flat} from the knowledge graph's flat zones."""
    return {e["target"].split("/", 1)[1]: e["source"].split("/", 1)[1] for e in kg["edges"]
            if e["type"] == "bot:hasSpace" and e["source"].startswith("zone/F")}


def rooms_reached(nav, net, t):
    """{room} type t gets to from the street over the navigation graph's links 04d marks usable for it."""
    room = [n[nav["node_fields"].index("room")] for n in nav["nodes"]]
    adj = defaultdict(list)
    for k, (a, b, *_) in enumerate(nav["edges"]):
        if net["network"][t][k] < 0:
            adj[a].append(b)
            adj[b].append(a)
    seen = set(nav["approach"].values())
    todo = list(seen)
    while todo:
        for m in adj[todo.pop()]:
            if m not in seen:
                seen.add(m)
                todo.append(m)
    return {room[n] for n in seen}


def reached(graphs, cid, room, t):
    """True/False: whether type t gets to the room, from the graph that answers the case; None when it isn't built."""
    kg, access, nav, net = graphs
    if cid in FLAT_CASES:
        return None if not (kg and access) else flat_of(kg)[room] in access["results"][t]["roundTrip"]
    return None if not (nav and net) else room in rooms_reached(nav, net, t)


def main():
    exp = load(OUT / "expected.json")
    checks, elements = load(CHECKS), load(ELEMENTS)
    graphs = load(KNOWLEDGE), load(ACCESS), load(NAVIGATION), load(NETWORK)
    if not exp or not checks:
        sys.exit("run synthetic_building.py and then run_building_analysis.py on the case first (see docs/synthetic-building.md)")
    runs = {s["stair"]: s["runs"] for s in exp["ids"]["stairs"].values()}
    cls_of = {d["id"]: d["cls"] for d in (elements or {}).get("doors", [])}
    lines, statuses = [], []
    for case in exp["edge_cases"]:
        cid, feat, expect = case["id"], case["feature"], case["expect"]
        if feat in ("route",):
            room = case["elements"][0]
            if reached(graphs, cid, room, "C1") is None:
                statuses.append("todo")
                lines.append(f"todo   {cid}  {case['what']}: not run yet (needs 05, or 04c and 04d)")
                continue
            if isinstance(expect, str):                       # EC12: "not reached by any class"
                got = {(r, c): reached(graphs, cid, r, c) for r in case["elements"] for c in ("C1", "C4", "C7")}
                bad = [k for k, v in got.items() if v]
                statuses.append("WRONG" if bad else "ok")
                lines.append(f"{'WRONG' if bad else 'ok':5}  {cid}  {case['what']}: {'reached by ' + str(bad) if bad else 'reached by none'}")
                continue
            got = {c: reached(graphs, cid, room, c) for c in expect}
            wrong = [c for c, v in expect.items() if got[c] is not None and got[c] != v.startswith("reached")]
            statuses.append("WRONG" if wrong else "ok")
            lines.append(f"{'WRONG' if wrong else 'ok':5}  {cid}  {case['what']}: reached by "
                         f"{sorted(c for c, v in got.items() if v)}" + (f"  <- {wrong}" if wrong else ""))
        elif feat == "02a class":
            got = cls_of.get(case["elements"][0])
            ok = got == expect
            statuses.append("ok" if ok else "WRONG")
            lines.append(f"{'ok' if ok else 'WRONG':5}  {cid}  {case['what']}: expected {expect}, found {got}")
        elif isinstance(expect, dict) and all(isinstance(v, dict) for v in expect.values() if not isinstance(v, str)) \
                and any(isinstance(v, dict) for v in expect.values()):
            for f, e in expect.items():                       # several features: {P4: {...}, D3: {...}}
                if isinstance(e, str):
                    lines.append(f"note   {cid}  {f}: {e}")
                    continue
                if not checked(checks, f):
                    lines.append(f"note   {cid}  {f}: 02d has no check for this feature")
                    continue
                s, line = compare(cid, f"{case['what']} [{f}]", e, failing(checks, f, case["elements"], runs))
                statuses.append(s)
                lines.append(line)
        elif isinstance(expect, dict) and not checked(checks, feat):
            lines.append(f"note   {cid}  {feat}: 02d has no check for this feature")
        elif isinstance(expect, dict):
            s, line = compare(cid, f"{case['what']} [{feat}]", expect, failing(checks, feat, case["elements"], runs))
            statuses.append(s)
            lines.append(line)
        else:
            lines.append(f"note   {cid}  {case['what']}: {expect}")
    print("\n".join(lines))
    n = {s: statuses.count(s) for s in ("ok", "WRONG", "todo")}
    print(f"\n{n['ok']} ok, {n['WRONG']} wrong, {n['todo']} not run yet")
    if n["WRONG"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
