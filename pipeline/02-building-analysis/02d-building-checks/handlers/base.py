"""What every check is made of: its result, its findings, its proposals, and the helpers that grade them.

The shape follows a rule-handler pattern:
a check *evaluates* (read-only, never raises for a problem in the building) and may *resolve*. Here a
resolver never edits the IFC: it proposes the change that would make each failing element pass, for a
standard or a robot class ("no interventions", Jabi 2026-10-19; proposals are a what-it-would-take
column for O4, not a fix). Name, group and text come from the catalogue, not from the check.

Statuses, kept apart so a partial test never reads as a pass:

    PASS      tested and met
    FAIL      tested and broken: an element misses a robot class's limit
    WARN      nothing broken, but part could not be tested (named in `untested`). A pattern rule not yet checked
              against plans is noted there too, but doesn't stop a PASS: a feature passes when every class's
              threshold is met (user, 2026-11-15)
    BLOCKED   an input the check needs is missing (IFC data, a robot parameter, or the feature is
              operational: a survey, not geometry)
    N/A       the building has none of the feature (no lift, no ramp)
    ERROR     the check itself crashed: a code fault, never a building problem
    NO FIT RULE  the feature has no fit rule in O2 yet: what the check found is kept, as information only

Fit only (user, 2026-11-15): every judgement is a robot class's limit, from 00's robot-classes.json (the rule is
O2's). Compliance with published standards was removed from 02d; it is to come back through the robot classes.
"""

from dataclasses import dataclass, field
from typing import Callable

PASS, FAIL, WARN, BLOCKED, NA, ERROR = "PASS", "FAIL", "WARN", "BLOCKED", "N/A", "ERROR"
NO_RULE = "NO FIT RULE"


@dataclass
class Finding:
    """One element (or the building) against one threshold."""
    message: str
    element: str | None = None      # D123, R4, a step id; None for the whole building
    storey: str | None = None
    value: float | str | None = None
    expected: str | None = None
    against: str | None = None      # the standard or robot class it was judged against
    verdict: str = "fail"           # fail, pass, untested, info


@dataclass
class Proposal:
    """What it would take: a change to the building, or to the model's data. Never applied."""
    change: str
    element: str | None = None
    kind: str = "building"          # building: a physical change. data: what the model must record
    for_: list = field(default_factory=list)   # standards or classes the change satisfies


@dataclass
class Result:
    status: str
    summary: str
    findings: list = field(default_factory=list)
    untested: list = field(default_factory=list)
    counts: dict = field(default_factory=dict)       # population, per-standard levels met, per-class fit
    proposals: list = field(default_factory=list)


SOURCES = {
    "ifc": "the healed IFC (01)",
    "05": "01's rooms and doors",
    "06a": "02a's element classes",
    "06b": "02b's room shapes",
    "06c": "02c's zones",
    "00": "00's robot classes",
    "survey": "a survey of the building (not in any model)",
    "operator": "the building's operator (not in any model)",
}


@dataclass(frozen=True)
class Need:
    """One input a check reads.

    name      the input, as the context knows it (Context.INPUTS): "door.clear_width", "robot.width"
    source    where it comes from: a key of SOURCES
    detail    exactly where, in that source: "IfcDoor.OverallWidth − 0.075", "Pset_DoorCommon.HasDrive"
    required  missing everywhere → BLOCKED. Not required: missing → the part it serves is untested
    Partly present (some doors, not all) → untested for the rest, whether required or not.
    """
    name: str
    source: str
    detail: str = ""
    required: bool = True


@dataclass
class Check:
    """One building feature: its id, everything it reads, and how it is evaluated and resolved.

    needs           every input the check reads, as Need; the orchestrator gates on them and records
                    how much of each the building has (the coverage table)
    not_applicable  ctx → reason when the building has none of the feature, else None → N/A
    evaluate        (rule, ctx) → Result; read-only
    resolve         (rule, ctx, result) → [Proposal]; default: the proposals evaluate already made
    """
    id: str
    evaluate: Callable
    needs: tuple = ()
    not_applicable: Callable | None = None
    resolve: Callable | None = None


def operational(fid, needs, not_applicable=None):
    """A feature no model holds: BLOCKED until its survey or operator inputs exist, N/A where the building has none of
    it (no lift: no lift's landing gap to survey). Never evaluated yet."""
    def evaluate(rule, ctx):
        raise NotImplementedError(f"{fid}: evaluating survey or operator data is not written yet")
    return Check(fid, evaluate=evaluate, needs=needs, not_applicable=not_applicable)


# ---------------- grading

def met(value, threshold, direction):
    if isinstance(threshold, (list, tuple)):
        return all(met(v, t, direction) for v, t in zip(value, threshold))
    return value >= threshold - 1e-9 if direction == "at_least" else value <= threshold + 1e-9


def class_entry(robot, fid):
    """The class's own entry for one O2 feature, from 00's robot-classes.json: {name, op, [plus], limit, basis, source}.

    The rule is O2's (the feature catalogue's fit rule); 00 applied it to the class's own values to make the limit
    (user, 2026-11-15: fit thresholds live in each robot class). None when 00 has no entry for the feature.
    """
    return next((group[fid] for group in robot.get("features", {}).values() if fid in group), None)


def fit_limit(entry, extra=0.0):
    """The value an element must reach for the class: its limit, plus the element's extra (a door's swing) where the
    class's entry says so. None when the class isn't judged on the feature (n/a, unknown, missing)."""
    if entry is None or entry["limit"] is None:
        return None
    return entry["limit"] + (extra if entry.get("plus") else 0.0)


def fmt(v, unit="m"):
    if isinstance(v, (list, tuple)):
        return " x ".join(fmt(x, unit) for x in v)
    if isinstance(v, float):
        if unit == "slope":
            return f"1:{1 / v:.0f}" if v > 0 else "flat"
        return f"{v:.3f} m" if unit == "m" else f"{v:g}"
    return str(v)


def grade(rule, ctx, items, value, label, extra=lambda item: 0.0, unit=None):
    """Grade elements on one measured value against each robot class's limit, and nothing else.

    items   the elements, each with "id" and "storey"
    value   item → the measured value, or None when it can't be measured (→ untested)
    extra   item → what a class adds to its limit where its entry says so (a door's swing)
    Every limit is the class's own, from 00's robot-classes.json (the rule is O2's); compliance with published
    standards was removed (user, 2026-11-15: "remove it, we will route it through classes").
    Returns a Result: FAIL when an element misses any class's limit, with the classes it fails in the summary.
    Proposals give, per failing element, the value that fits every class it fails.
    """
    unit = unit or rule.get("unit", "m")
    findings, proposals, untested = [], [], []
    counts = dict(population=len(items), measured=0, fit={rid: dict(pass_=0, fail=0) for rid in ctx.robots}, elements=[])
    entries = {rid: class_entry(robot, rule["id"]) for rid, robot in ctx.robots.items()}
    judged = {rid: e for rid, e in entries.items() if e and e["limit"] is not None}
    silent = sorted(rid.removeprefix("robot.").upper() for rid, e in entries.items() if e and e["basis"] == "unknown")
    if silent:
        untested.append(f"fit for {', '.join(silent)}: the class has no value and no standard stands in (00)")
    if not judged:
        bases = {e["basis"] for e in entries.values() if e}
        status = NA if bases == {"n/a"} else NO_RULE if bases == {"missing"} else WARN
        return Result(status, f"no robot class is judged on it ({', '.join(sorted(bases)) or 'no entry in 00'})",
                      untested=untested, counts=dict(population=len(items)))
    failed = 0
    for item in items:
        v = value(item)
        if v is None:
            untested.append(f"{item['id']}: {label} not measurable")
            continue
        counts["measured"] += 1
        counts["elements"].append(item["id"])    # judged: with the failures, what a class passes follows
        targets = []
        for rid, entry in judged.items():
            limit = fit_limit(entry, extra(item))
            ok = met(v, limit, "at_least" if entry["op"] == ">=" else "at_most")
            counts["fit"][rid]["pass_" if ok else "fail"] += 1
            if not ok:
                findings.append(Finding(f"{label} {fmt(v, unit)} doesn't fit {ctx.robots[rid]['label']}", item["id"],
                                        item.get("storey"), v, f"{entry['op']} {fmt(limit, unit)}", rid))
                targets.append((limit, rid, entry["op"]))
        if targets:
            failed += 1
            target = (max if targets[0][2] == ">=" else min)(t for t, _, _ in targets)
            proposals.append(Proposal(f"make {label} {fmt(target, unit)} (now {fmt(v, unit)})", item["id"],
                                      for_=sorted({who for _, who, _ in targets})))
    counts["fit"] = {k: v for k, v in counts["fit"].items() if v["pass_"] or v["fail"]}
    subject = f"{counts['measured']} of {len(items)} measured"
    name = lambda rid: rid.removeprefix("robot.").upper()
    if failed:
        fails = ", ".join(f"{name(rid)} {v['fail']}" for rid, v in counts["fit"].items() if v["fail"])
        fits = [name(rid) for rid, v in counts["fit"].items() if not v["fail"]]
        status, summary = FAIL, f"{failed} of {counts['measured']} fail a class: {fails}" + (f"; {', '.join(fits)} fit all" if fits else "")
    elif untested or not counts["measured"]:
        status, summary = WARN, f"no class fails ({subject})"
    else:
        status, summary = PASS, f"all {counts['measured']} fit every class judged"
    return Result(status, summary, findings, untested, counts, proposals)


def grade_ability(rule, ctx, items, kind, label):
    """Grade elements by what they are against each class's ability (an O2 ability rule, as 00's lists).

    kind   item → the element's kind ("manual", "opening", …)
    An element passes for a class when its kind is in the class's `passes`, fails when it is in `fails`, and is
    untested otherwise (a kind O2 doesn't decide for that ability: a sensor door, a door whose drive isn't recorded).
    """
    findings, untested = [], []
    counts = dict(population=len(items), measured=len(items), fit={rid: dict(pass_=0, fail=0, untested=0) for rid in ctx.robots},
                  passed={rid: [] for rid in ctx.robots}, elements=[i["id"] for i in items])
    entries = {rid: class_entry(robot, rule["id"]) for rid, robot in ctx.robots.items()}
    judged = {rid: e for rid, e in entries.items() if e and isinstance(e["limit"], dict)}
    if not judged:
        return Result(NO_RULE, "no robot class is judged on it", counts=dict(population=len(items)))
    open_kinds = {}
    for item in items:
        k = kind(item)
        for rid, e in judged.items():
            if k in e["limit"]["passes"]:
                counts["fit"][rid]["pass_"] += 1
                counts["passed"][rid].append(item["id"])
            elif k in e["limit"]["fails"]:
                counts["fit"][rid]["fail"] += 1
                findings.append(Finding(f"{label} {k}: {ctx.robots[rid]['label']} can't pass it", item["id"], item.get("storey"),
                                        k, f"one of {', '.join(e['limit']['passes'])}", rid))
            else:
                counts["fit"][rid]["untested"] += 1
                open_kinds.setdefault(k, set()).add(rid.removeprefix("robot.").upper())
    for k, who in sorted(open_kinds.items()):
        untested.append(f"{k}: untested for {', '.join(sorted(who))} (O2's rule doesn't decide it)")
    counts["fit"] = {k: v for k, v in counts["fit"].items() if k in judged}
    name = lambda rid: rid.removeprefix("robot.").upper()
    fails = {rid: v["fail"] for rid, v in counts["fit"].items() if v["fail"]}
    if fails:
        status = FAIL
        summary = f"{sum(1 for i in items if any(f.element == i['id'] for f in findings))} of {len(items)} fail a class: " + \
                  ", ".join(f"{name(r)} {n}" for r, n in fails.items())
    elif untested:
        status, summary = WARN, f"no class fails; {sum(v['untested'] for v in counts['fit'].values())} untested"
    else:
        status, summary = PASS, f"all {len(items)} pass every class judged"
    return Result(status, summary, findings, untested, counts)


def recorded(items, describe, what, untested=()):
    """A feature with no threshold yet: list what is there.

    None found → PASS (WARN if part of the search couldn't be made). Some found → WARN: they are
    recorded, but nothing can judge them until O2 sets a threshold.
    """
    findings = [Finding(describe(i), i.get("id"), i.get("storey"), verdict="info") for i in items]
    if not items:
        return Result(WARN if untested else PASS, f"no {what} found", [], list(untested), dict(population=0))
    return Result(WARN, f"{len(items)} {what}", findings, list(untested) + ["no threshold set yet (O2: to be set)"],
                  dict(population=len(items)))
