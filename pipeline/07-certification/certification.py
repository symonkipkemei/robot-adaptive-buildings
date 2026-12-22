"""Step 07: certification. Rates whether every front door can be served by each robot class, and whether the service
survives disruption (O4). It runs no robot: 06's deliveries ran them; this step reports and rates.

    05's access graph (per class, which zones and elements between the street and the front doors it can use, from
    03's checks) + 03's verdicts (rr:Check) + 06's deliveries
        │
        ├─ gate   G1 a way in (the class reaches a common space from the street), G2 enough evidence
        ├─ A      the class's access graph: whether its flat is in the round trip, else the fewest failing nodes
        │         and arcs to fix for one (05's fewestFixes), with the cause; scored on the direct way to the door
        │         (fewest steps, any class): the share of what is judged on it the class can use
        ├─ B      06's delivery alone, nothing going wrong, to the door and back; there and back also scored apart
        ├─ C      06's same delivery under each disruption (D1-D5, see 06-simulation/deliveries.py)
        └─ checks the knowledge graph's checks (03's verdicts) on the elements each class meets: passed, failed,
                  how many failures close a route. Evidence beside the level, not a pillar: A already counts the
                  failures that close a route, so a score here would count them twice
        ▼
    certificate.json (levels, scores, the matrix, causes, fixes, evidence) and report.md

Which nodes and approach arcs a class can use is 05's access graph (passage features; a front door counts nothing, being
the destination); the front doors are 05's, every one scored. Other 02d failures on a delivery's route are listed as
flagged: they don't decide a pillar. The single points of failure in the report are the access graph's. A directional
check (one per side) counts once, at its worse side.

Reads 05's access-graph.v4.json, 03's knowledge-graph.v5.json, 02d's building-checks.json (statuses, P4's untested),
02c's zones.json (how the flats were found), 02a's elements.json, 01's assumptions.json (converted data), 04d's
class-network.json and 06's deliveries.json. Writes outputs/<case>/certificate.json and report.md.

    python certification.py                        # the synthetic building
    python certification.py "Building B"   # any case 06's deliveries ran on
"""

import json
import statistics
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))                     # pipeline/: pipeline_outputs
sys.path.insert(0, str(HERE.parent / "06-simulation"))     # 06's building, planner and simulation
from pipeline_outputs import outputs  # noqa: E402
from frameworks import FRAMEWORKS  # noqa: E402
import dynamics as dyn  # noqa: E402
from dynamics import access, bare  # noqa: E402
from deliveries import fronts_reached  # noqa: E402

SPEC = FRAMEWORKS / "certification" / "certification.json"
CHECKS = outputs("02-building-analysis/02d-building-checks")
ELEMENTS = outputs("02-building-analysis/02a-element-classification")
ZONES = outputs("02-building-analysis/02c-zone-classification")
EXPORTS = outputs("01-building-data/ifc")
WORST = {"Fail": 2, "Unknown": 1, "Pass": 0}
OUT = outputs("07-certification")
DEFAULT_CASE = "SYN - Synthetic Building"


# ---------------------------------------------------------------- verdicts

def verdicts(case, kg):
    """({element or space: {class: {feature: PASS|FAIL|UNKNOWN}}}, {(element, feature): proposal}, not judged
    [feature], survey [(feature, what)], 02d's checks by feature), from 03's rr:Check nodes, a directional pair at its
    worse side; the statuses from 02d."""
    checks = {c["id"]: c for c in load(CHECKS / case / "building-checks.json")["checks"]}
    node, ends = {n["id"]: n for n in kg["nodes"]}, defaultdict(dict)
    for e in kg["edges"]:
        if e["type"] in ("rr:feature", "rr:robotType", "rr:element", "rr:space"):
            ends[e["source"]][e["type"]] = bare(e["target"])
    v, proposals = defaultdict(lambda: defaultdict(dict)), {}
    for cid, x in ends.items():
        n, f, el = node[cid], x["rr:feature"], x.get("rr:element") or x["rr:space"]
        if n.get("proposal"):
            proposals[(el, f)] = n["proposal"]
        had = v[el][x["rr:robotType"]].get(f, "PASS").capitalize()
        v[el][x["rr:robotType"]][f] = max(had, n["verdict"], key=WORST.get).upper()
    not_judged = sorted(f for f, c in checks.items() if c["status"] == "NO FIT RULE")
    survey = sorted((f, c["parameter"]) for f, c in checks.items() if c["status"] == "BLOCKED")
    return v, proposals, not_judged, survey, checks


# ---------------------------------------------------------------- one cell: 06's delivery, judged

def cell_of(b, ctx, d):
    """The cell for one front door and class: A (the access graph's round trip and fewest fixes), and 06's delivery
    (B, the route, C) with the evidence on its route."""
    c, front, flat = d["cls"], d["door"], d["flat"]
    v, g4 = ctx["v"], ctx["access"]
    cell = dict(flat=flat, door=front, door_name=d["door_name"], cls=c)
    way = access.direct(g4, front)
    trip = flat in g4.results[c]["roundTrip"]
    fix = [] if trip else g4.results[c]["fewestFixes"].get(flat)
    a_fails = [dict(element=x, name=b.label(x.split(">")[-1]),
                    cause=access.cause((g4.g.edges[x.split(">")] if ">" in x else g4.g.nodes[x])["use"][c])) for x in fix or []]
    if fix is None:
        a_fails = [dict(element=flat, name=flat, cause="no element joins it to the street, even with everything fixed")]
    judged = sum("use" in g4.g.nodes[x] for x in way[1:]) + sum(g4.g.edges[u, x]["role"] == "approach" for u, x in zip(way, way[1:]))
    score = 1.0 if trip else round(1 - len(access.blocked(g4, c, way)) / judged, 3) if judged else 0.0
    cell["A"] = dict(result="PASS" if trip else "FAIL", score=score, fails=a_fails, flagged=[])
    if "route" in d:
        cell["route"] = d["route"]
        cell["completeness"] = completeness(v, c, d["elements"])
        filt = set(ctx["filter"]["passage"])         # doorstep failures at the front door close nothing: flagged
        cell["A"]["flagged"] = [dict(element=el, name=b.label(el), feature=f) for el in d["elements"]
                                for f, st in v.get(el, {}).get(c, {}).items() if st == "FAIL" and f not in filt]
    route = d["elements"] if "route" in d else way[1:]
    cell["checks"] = checks_on(v, c, route, ctx["filter"])
    cell["B"] = d["B"]
    cell["runs"] = d["runs"]
    if "C" in d:
        cell["C"] = d["C"]
    return cell


def checks_on(v, cid, elements, filt):
    """The knowledge graph's checks (03's measures edges) on these elements for one class: {passed, failed, closes (the
    failed ones whose feature closes a route), unknown, pairs [[element, feature, verdict]]}. The elements are the
    delivery's route, or the direct way (05) when nothing was delivered, so a door that isn't served still shows the
    checks that stop it."""
    stop = set(filt["passage"])
    pairs = [[el, f, st] for el in dict.fromkeys(elements) for f, st in v.get(el, {}).get(cid, {}).items()]
    return dict(passed=sum(st == "PASS" for *_, st in pairs), failed=sum(st == "FAIL" for *_, st in pairs),
                closes=sum(st == "FAIL" and f in stop for _, f, st in pairs), unknown=sum(st == "UNKNOWN" for *_, st in pairs),
                pairs=pairs)


def class_checks(cells, filt):
    """checks_on over every element and feature a class meets at any front door, each pair counted once."""
    seen = {(el, f): st for x in cells for el, f, st in x.get("checks", {}).get("pairs", [])}
    stop = set(filt["passage"])
    return dict(passed=sum(st == "PASS" for st in seen.values()), failed=sum(st == "FAIL" for st in seen.values()),
                closes=sum(st == "FAIL" and f in stop for (_, f), st in seen.items()),
                unknown=sum(st == "UNKNOWN" for st in seen.values()))


def completeness(v, cid, elements):
    known = total = 0
    for el in elements:
        for s in v.get(el, {}).get(cid, {}).values():
            total += 1
            known += s != "UNKNOWN"
    return dict(known=known, judged=total)


# ---------------------------------------------------------------- gate, scores, levels

def gate(b, ctx, case):
    """{class: {G1, G2, why}} and the building's evidence gaps."""
    elements = {d["id"]: d for d in load(ELEMENTS / case / "elements.json")["doors"]}
    gaps = []
    for d in b.entrances:
        if elements.get(d, {}).get("step") is None:
            gaps.append(f"entrance {b.label(d)}: step not measured")
    untested = ctx["checks"].get("P4", {}).get("untested", [])
    for d in b.entrances:
        if any(d in u for u in untested):
            gaps.append(f"entrance {b.label(d)}: {next(u for u in untested if d in u)}")
    zones = ZONES / case / "zones.json"
    methods = {z.get("method") for z in (load(zones)["zones"] if zones.exists() else [])}
    if not any(m and "label" in m for m in methods):
        gaps.append(f"front doors inferred ({', '.join(sorted(m for m in methods if m))}), not labelled")
    ass = EXPORTS / case / "assumptions.json"
    if ass.exists():
        a = json.loads(ass.read_text()).get("assumed", {})
        gaps += [f"assumed in the data: {k}" for k in a if any(w in k for w in ("entrance", "ground"))]
    out, g4 = {}, ctx["access"]
    for c in b.classes:
        nodes = access.reached(g4, access.usable(g4, c))
        stops = [f"{b.label(x.split('>')[-1])}: {why}" for e in g4.g.successors("site") for x, why in access.blocked(g4, c, ["site", e])]
        ok = any(g4.g.nodes[n]["type"] == "space" for n in nodes)
        out[c] = dict(G1=ok, G2=not gaps, why=None if ok else "no way in: " + ("; ".join(stops) or "no entrance it can pass"))
    return out, gaps


def pillar(cells, key, passes, score):
    tested = [x for x in cells if key in x]
    vals = [score(x) for x in tested]
    ok = [x for x in tested if passes(x)]
    worst = min(tested, key=score) if tested else None
    return dict(coverage=round(len(ok) / len(cells), 3) if cells else None, passed=len(ok), of=len(cells),
                median=round(statistics.median(vals), 3) if vals else None,
                worst=dict(door=worst["door_name"], flat=worst["flat"], score=round(score(worst), 3),
                           why=why_cell(worst, key)) if worst else None)


def why_cell(x, key):
    if key == "A":
        return "; ".join(f"{f['name']}: {f['cause']}" for f in x["A"]["fails"]) or x["A"]["result"]
    if key == "B":
        return x["B"]["result"] + (f": {x['B'].get('why')}" if x["B"].get("why") else "")
    return "; ".join(f"{t['id']} {t['what']}: {t['result']}" for t in x["C"]["tests"] if t["result"] != "PASS") or "PASS"


def level(g, a, bb, cc, comp, survey):
    if not g["G1"]:
        return 0, "Not certified", g["why"]
    if bb["coverage"] < 1:
        return 0, "Not certified", f"serves {bb['passed']} of {bb['of']} front doors"
    if cc["coverage"] < 1:
        return 1, "Served", f"every front door; {cc['of'] - cc['passed']} fail a disruption"
    if not g["G2"] or comp < 1 or survey:
        return 2, "Resilient", "every front door, every disruption; evidence incomplete"
    return 3, "Verified", "every front door, every disruption, nothing unknown"


# ---------------------------------------------------------------- main

def certify(case):
    spec = load(SPEC)
    runs = dyn.OUTPUTS / case / "deliveries.json"
    if not runs.exists():
        sys.exit(f"{runs} not found: run 06's deliveries first: python pipeline/06-simulation/deliveries.py \"{case}\"")
    delivered = {(d["cls"], d["door"]): d for d in load(runs)["deliveries"]}
    b = dyn.Building(case)
    b.case = case
    v, proposals, not_judged, survey, checks = verdicts(case, b.kg)
    g4 = access.load(case)
    ctx = dict(v=v, checks=checks, access=g4, reached={c: fronts_reached(g4, c) for c in b.classes},
               filter=load(dyn.NETWORK / case / "class-network.json")["filter"])
    fronts = [(f["flat"], f["door"]) for f in access.fronts(g4)]
    out = dict(case=case, framework=spec["framework"], version=spec["version"], ran=time.strftime("%Y-%m-%d %H:%M"),
               front_doors=len(fronts), set_aside=[], classes=list(b.classes))
    if not b.entrances:
        out.update(assessed=False, why="no entrance in the model (02a): no class has a way in")
        return out
    gates, gaps = gate(b, ctx, case)
    cells, t0 = [], time.time()
    for c in b.classes:
        for flat, door in fronts:
            if not gates[c]["G1"]:
                cells.append(dict(flat=flat, door=door, door_name=b.label(door), cls=c, gate=gates[c]["why"]))
                continue
            if (c, door) not in delivered:
                sys.exit(f"06's deliveries have no {c} to {door}: they are older than 05's front doors; rerun 06's deliveries")
            cells.append(cell_of(b, ctx, delivered[(c, door)]))
    certificate, scores = [], {}
    for c in b.classes:
        cs = [x for x in cells if x["cls"] == c]
        live = [x for x in cs if "gate" not in x]
        a = pillar(live, "A", lambda x: x["A"]["result"] == "PASS", lambda x: x["A"].get("score", 0.0)) if live else None
        bb = pillar(live, "B", lambda x: x["B"]["result"] == "PASS", lambda x: 1.0 if x["B"]["result"] == "PASS" else 0.0) if live else None
        if bb:
            bb.update({leg: round(sum(x["B"][leg]["result"] == "PASS" for x in live) / len(live), 3) for leg in ("there", "back")})
        cc = pillar(live, "C", lambda x: x["C"]["survived"] == x["C"]["applicable"],
                    lambda x: x["C"]["survived"] / x["C"]["applicable"] if x["C"]["applicable"] else 1.0) if live else None
        if cc:
            cc["of"] = len(cs)
            cc["coverage"] = round(cc["passed"] / len(cs), 3)
        kn = sum(x.get("completeness", {}).get("known", 0) for x in cs)
        tot = sum(x.get("completeness", {}).get("judged", 0) for x in cs)
        comp = kn / tot if tot else 0.0                    # nothing judged (no route at all) is nothing known
        lv, name, why = level(gates[c], a, bb or dict(coverage=0, passed=0, of=len(cs)), cc or dict(coverage=0, passed=0, of=len(cs)),
                              comp, survey) if live else (0, "Not certified", gates[c]["why"])
        scores[c] = dict(A=a, B=bb, C=cc, checks=class_checks(cs, ctx["filter"]), completeness=round(comp, 3), gate=gates[c])
        certificate.append(dict(cls=c, label=b.classes[c].get("label") or c, level=lv, name=name, why=why))
    out.update(assessed=True, certificate=certificate, scores=scores, gaps=gaps, survey=[f"{f} {w}" for f, w in survey],
               not_judged=not_judged, causes=causes(cells), fixes=fixes(b, ctx, cells, proposals),
               single_points_of_failure={c: {("space " if g4.g.nodes[k]["type"] == "space" else "") + b.label(k): flats
                                             for k, flats in g4.results[c]["singlePointsOfFailure"].items()} for c in b.classes},
               cells=cells, seconds=round(time.time() - t0, 1))
    return out


def causes(cells):
    """[(cause, door x class pairs)] most first: A's failing features, B's failures, C's failed disruptions."""
    n = Counter()
    for x in cells:
        if "gate" in x:
            n[f"gate: {x['gate']}"] += 1
            continue
        for f in x["A"].get("fails", []):
            n[f"A {f['name']}: {f['cause']}"] += 1
        if x["B"]["result"] != "PASS":
            leg = "back " if x["B"]["there"]["result"] == "PASS" else ""
            n[f"B {leg}{x['B']['result']}: {x['B'].get('why') or ''}"[:200]] += 1
        for t in x.get("C", {}).get("tests", []):
            if t["result"] != "PASS":
                n[f"C {t['id']} {t['what']}: {t['result']}"] += 1
    return n.most_common(25)


def fixes(b, ctx, cells, proposals):
    """[{element, feature, change, unlocks}] 03's proposals on the checks that close an access-graph node or approach
    arc, by the door x class pairs the access graph would then reach with each failing node and arc forced usable (B
    and C are not re-run)."""
    g4, tried = ctx["access"], defaultdict(set)
    things = [(x, d) for x, d in g4.g.nodes(data=True)] + [(f"{u}>{w}", a) for u, w, a in g4.g.edges(data=True)]
    for x, d in things:
        for c, u in d.get("use", {}).items():
            for cause in u["cause"]:
                if "feature" in cause:
                    tried[(x.split(">")[-1], cause["feature"])].add((c, x))
    out = []
    for (el, f), uses in tried.items():
        unlocks, classes = 0, sorted({c for c, _ in uses})
        for c in classes:
            unlocks += len(fronts_reached(g4, c, force={i for cc, i in uses if cc == c}) - ctx["reached"][c])
        if unlocks:
            out.append(dict(element=b.label(el), feature=f, change=proposals.get((el, f), "see 02d"), classes=classes, unlocks=unlocks))
    return sorted(out, key=lambda r: -r["unlocks"])


def report(o):
    """report.md from the certificate."""
    if not o.get("assessed"):
        return f"# {o['case']}: not assessed\n\n{o['why']}\n"
    L = [f"# Certificate: {o['case']}", "", f"{o['framework']} v{o['version']}, {o['ran']}. {o['front_doors']} front doors "
         f"x {len(o['classes'])} classes.", "", "## Certificate", "", "| Class | Level | | Why |", "|---|---|---|---|"]
    L += [f"| {c['cls']} | {c['level']} | {c['name']} | {c['why']} |" for c in o["certificate"]]
    L += ["", "## Pillar scores", "", "| Class | A coverage | A median | B coverage (there / back) | C coverage | C median | Completeness | Worst door (B) |",
          "|---|---|---|---|---|---|---|---|"]
    for c, s in o["scores"].items():
        if not s["A"]:
            L.append(f"| {c} | gate | | | | | | {s['gate']['why']} |")
            continue
        w = s["B"]["worst"]
        L.append(f"| {c} | {s['A']['coverage']:.0%} | {s['A']['median']} | {s['B']['coverage']:.0%} ({s['B']['there']:.0%} / {s['B']['back']:.0%}) | {s['C']['coverage']:.0%} | "
                 f"{s['C']['median']} | {s['completeness']:.0%} | {w['door']}: {w['why'][:90] if w['score'] < 1 else '-'} |")
    L += ["", "## Matrix", "", "Each cell: A / B / C survived of applicable.", "",
          "| Flat | Door | " + " | ".join(o["classes"]) + " |", "|---|---|" + "---|" * len(o["classes"])]
    by = defaultdict(dict)
    for x in o["cells"]:
        by[(x["flat"], x["door_name"])][x["cls"]] = x
    for (flat, door), row in by.items():
        L.append(f"| {flat} | {door} | " + " | ".join(cell_text(row.get(c)) for c in o["classes"]) + " |")
    L += ["", "## Causes, most door x class pairs first", ""] + [f"- {n} x {c}" for c, n in o["causes"]]
    L += ["", "## Fixes, by door x class pairs a route would then reach", ""]
    L += [f"- {f['element']} ({f['feature']}): {f['change']}; {', '.join(f['classes'])}: {f['unlocks']} pairs" for f in o["fixes"]] or ["- none"]
    L += ["", "## Evidence", "", "Gaps (G2): " + ("; ".join(o["gaps"]) or "none"),
          "", "Needing a survey (never in a model): " + "; ".join(o["survey"]),
          "", "Not judged (no fit rule yet): " + ", ".join(o["not_judged"]), ""]
    return "\n".join(L)


def cell_text(x):
    if x is None:
        return ""
    if "gate" in x:
        return "G1"
    a = "A✓" if x["A"]["result"] == "PASS" else "A✗" if x["A"]["result"] == "FAIL" else "A?"
    if x["B"]["result"] != "PASS":
        return f"{a} {x['B']['result']}"
    return f"{a} B✓ C {x['C']['survived']}/{x['C']['applicable']}"


def load(path):
    return dyn.load(path)


def main():
    case = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_CASE
    o = certify(case)
    out = OUT / case
    out.mkdir(parents=True, exist_ok=True)
    (out / "certificate.json").write_text(json.dumps(o, indent=1, default=str))
    (out / "report.md").write_text(report(o))
    if not o.get("assessed"):
        print(f"{case}: not assessed: {o['why']}")
        sys.exit(2)
    for c in o["certificate"]:
        print(f"  {c['cls']}  Level {c['level']}  {c['name']:13} {c['why']}")
    print(f"-> {out / 'report.md'} ({o['seconds']:.0f} s)")


if __name__ == "__main__":
    main()
