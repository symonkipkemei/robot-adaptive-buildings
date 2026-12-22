"""03 step 4, checks: an rr:Check node per verdict, from 02d. One per feature × element (or space) × robot type, and
per side for a directional feature.

    rr:Check   verdict (Pass, Fail, Unknown) · value · expected · proposal
    edges      rr:feature, rr:robotType (to the T-Box), rr:element or rr:space (what it is about), and
               rr:approachedFrom (the side) exactly when the feature is directional

A feature 02d didn't judge (NO FIT RULE, BLOCKED, N/A) gets no checks. 02d names what it checked as D1008 (a door),
R32 (a room), #503 (a stair's part), D1008/R187 (a door seen from one side) or #507/landing step. Reports a
directional feature 02d judged once per element, not per side (sideNotJudged), and a reference with no node
(unresolved: curtain walls aren't nodes yet).

    add(build)
"""

from collections import Counter, defaultdict

from _lib_ import ids
from _lib_.inputs import UNJUDGED


def add(b):
    g, features = b.graph, b.features

    def resolve(ref):
        """(node id, side space id or None) for a 02d reference, or (None, None)."""
        head, _, tail = ref.partition("/")
        side = ids.space(tail) if tail.startswith("R") else None
        for nid in (ids.door(head), ids.space(head), b.part_of.get(head), ids.stair(head)):
            if nid in g.nodes:
                return nid, b.moved_side.get((nid, side), side)   # a door that opens on a space part (03 stairs)
        return None, None

    unresolved, no_side = Counter(), Counter()
    for c in b.inputs.checks["checks"]:
        fid = ids.feature(c["id"])
        if c["status"] in UNJUDGED or fid not in features:
            continue
        directional = features[fid]["directional"]

        def key(ref):
            target, side = resolve(ref)
            return (target, side if directional else None) if target else None

        fails = defaultdict(dict)   # (target, side) -> {class: finding}
        targets = set()
        for ref in c["counts"].get("elements", []):
            k = key(ref)
            if k:
                targets.add(k)
            else:
                unresolved[c["id"]] += 1
        for f in c["findings"]:
            if f["element"] and f["verdict"] == "fail":
                k = key(f["element"])
                if not k:
                    unresolved[c["id"]] += 1
                    continue
                targets.add(k)
                fails[k][f["against"]] = f
        proposals = defaultdict(dict)   # (target, side) -> {class: change}
        for p in c["proposals"]:
            k = key(p["element"]) if p.get("element") else None
            for cls in p.get("for", []):
                if k:
                    proposals[k][cls] = p["change"]
        verdict = verdicts(c, key)

        for target, side in sorted(targets, key=lambda k: (k[0], k[1] or "")):
            if directional and side is None:
                no_side[c["id"]] += 1
            on_space = g.nodes[target]["type"] == "bot:Space"
            for cls in c["counts"].get("fit", {}):
                f = fails[(target, side)].get(cls)
                cid = g.node(ids.check(c["id"], target, cls, side), "rr:Check",
                             verdict="Fail" if f else verdict(cls, (target, side)),
                             value=f["value"] if f else None, expected=f["expected"] if f else None,
                             proposal=proposals[(target, side)].get(cls))
                g.edge(cid, fid, "rr:feature")
                g.edge(cid, ids.robot_type(cls), "rr:robotType")
                g.edge(cid, target, "rr:space" if on_space else "rr:element")
                if side:
                    g.edge(cid, side, "rr:approachedFrom")

    for fid, n in sorted(no_side.items()):
        g.report("sideNotJudged", feature=fid, why=f"02d judges it once per element ({n}), not per side")
    for fid, n in sorted(unresolved.items()):
        g.report("unresolved", feature=fid, why=f"{n} 02d references name no node (curtain walls are not nodes yet)")


def verdicts(check, key):
    """(class, (target, side)) -> "Pass" or "Unknown", for a target 02d measured and the class doesn't fail.

    02d lists the targets each class passed where it can tell them apart; otherwise a class with nothing untested
    passed them all, and one with something untested is unknown on every target it doesn't fail. (The retired
    legacy graph's rule, on v5's ids.)"""
    counts = check["counts"]
    passed = {cls: {key(r) for r in refs} for cls, refs in counts.get("passed", {}).items()}

    def verdict(cls, target):
        if cls in passed:
            return "Pass" if target in passed[cls] else "Unknown"
        return "Unknown" if counts["fit"][cls].get("untested", 0) else "Pass"
    return verdict
