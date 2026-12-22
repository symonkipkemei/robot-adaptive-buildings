"""Run every rule in rules.json through its check, through these gates in this order:

    disabled                        → skipped
    (network features are not here: O2's evaluation network, routes and interaction, is checked apart)
    the building has none of it     → N/A (before BLOCKED: no lift needs no lift data)
    a required input is missing     → BLOCKED, with the data that would supply it as a proposal
    evaluate; a crash               → ERROR (a code fault, logged with its traceback)
    an optional input missing, or any input partly present → named in `untested`
    a pattern rule not yet checked against plans: noted in `untested`; the status is the classes' (user, 2026-11-15:
      "it should pass as long as the feature thresholds have been met")
    a feature with no fit rule in O2  → NO FIT RULE: its findings are kept as information, nothing is judged
then resolve: the proposals (never applied to the IFC).

Every check's result carries its coverage: for each input it declared, its source and how much of it
this building has. Across buildings, that is what a model holds against what the checks need (RQ2).
"""

import json
import traceback
from dataclasses import asdict
from pathlib import Path

from handlers import ALL
from handlers.base import BLOCKED, ERROR, NA, NO_RULE, PASS, SOURCES, WARN, Proposal, Result

RULES = Path(__file__).parent / "rules.json"


def load_rules(ctx):
    """rules.json joined to the catalogue and the checks; stops when any of them disagree, or a check names
    an input the context doesn't know, or gives it the wrong source."""
    rules = json.load(open(RULES))["rules"]
    ids = [r["id"] for r in rules]
    known = {fid for fid, f in ctx.catalogue.items() if f["evaluation"] != "network"}     # network features: checked apart
    problems = []
    if len(ids) != len(set(ids)):
        problems.append("rules.json lists an id twice")
    if set(ids) - known:
        problems.append(f"in rules.json, not a building feature in the catalogue: {sorted(set(ids) - known)}")
    if known - set(ids):
        problems.append(f"a building feature in the catalogue, not in rules.json: {sorted(known - set(ids))}")
    building = set(ids)
    if building - set(ALL):
        problems.append(f"building rules with no check: {sorted(building - set(ALL))}")
    if set(ALL) - building:
        problems.append(f"checks with no building rule: {sorted(set(ALL) - building)}")
    for check in ALL.values():
        for n in check.needs:
            if n.name not in ctx.INPUTS:
                problems.append(f"{check.id} needs {n.name!r}, which Context.INPUTS doesn't know")
            elif ctx.INPUTS[n.name][0] != n.source:
                problems.append(f"{check.id} gives {n.name} the source {n.source!r}; Context.INPUTS says {ctx.INPUTS[n.name][0]!r}")
    if problems:
        raise SystemExit("rules.json, the catalogue, the checks and the context disagree:\n  " + "\n  ".join(problems))
    return sorted(rules, key=lambda r: r["order"])


def describe(need):
    return f"{need.name} ({SOURCES[need.source]}{': ' + need.detail if need.detail else ''})"


def data_proposal(need):
    if need.source == "00":
        change = f"add robot parameter `{need.name.removeprefix('robot.')}` to the robot catalogue and step 00, with sources"
    elif need.source in ("survey", "operator"):
        change = f"collect {need.name} from {SOURCES[need.source].split(' (')[0]}" + (f": {need.detail}" if need.detail else "")
    else:
        change = f"record {need.name} in the model" + (f" ({need.detail})" if need.detail else "")
    return Proposal(change, kind="data")


def coverage(check, ctx):
    """[{input, source, detail, required, have, of}] for every input the check declared."""
    return [dict(input=n.name, source=n.source, detail=n.detail, required=n.required,
                 have=(c := ctx.coverage(n.name))[0], of=c[1]) for n in check.needs]


def run_one(rule, ctx):
    check = ALL[rule["id"]]
    try:
        reason = check.not_applicable(ctx) if check.not_applicable else None
        if reason:
            return Result(NA, reason), []
        cov = coverage(check, ctx)
        absent = [n for n, c in zip(check.needs, cov) if c["have"] == 0]
        if missing := [n for n in absent if n.required]:
            return Result(BLOCKED, "needs " + "; ".join(describe(n) for n in missing),
                          proposals=[data_proposal(n) for n in missing]), cov
        result = check.evaluate(rule, ctx)
    except Exception as e:                              # a code fault, never a building problem
        return Result(ERROR, f"the check failed to run: {type(e).__name__}: {e}",
                      untested=[traceback.format_exc(limit=4)]), []
    gaps = [f"{describe(n)} is not in this building" for n in absent] + \
           [f"{c['input']}: {c['have']} of {c['of']} have it" for c in cov if 0 < c["have"] < c["of"]]
    result.untested = gaps + result.untested
    if gaps and result.status == PASS:
        result.status = WARN
    if ctx.catalogue[rule["id"]]["rule_type"] == "pattern" and not rule.get("validated"):
        result.untested.append("pattern rule not yet checked against plans")
    if check.resolve:
        result.proposals = check.resolve(rule, ctx, result)
    result.proposals += [data_proposal(n) for n in absent]
    return result, cov


def without_rule(result):
    """A feature O2 gives no fit rule yet: nothing is judged. What its check found stays, as information, and so do the
    data proposals (what the model would have to record); a PASS or FAIL of its own would judge against no robot."""
    if result.status in (NA, ERROR):
        return result
    for f in result.findings:
        f.verdict = "info"
    result.proposals = [p for p in result.proposals if p.kind == "data"]
    result.summary = f"no fit rule in O2 yet; found: {result.summary}"
    result.status = NO_RULE
    return result


def run(ctx):
    """[{rule id, catalogue text, status, summary, needs, findings, untested, counts, proposals}] in catalogue order."""
    out = []
    for rule in load_rules(ctx):
        if not rule["enabled"]:
            continue
        feature = ctx.catalogue[rule["id"]]
        result, cov = run_one(rule, ctx)
        if not feature.get("fit"):
            result = without_rule(result)
        entry = dict(id=rule["id"], parameter=feature["parameter"], group=feature["group"], subgroup=feature["subgroup"],
                     rule_type=feature["rule_type"], evaluation=feature["evaluation"]) | asdict(result)
        entry["needs"] = cov
        for p in entry["proposals"]:
            p["for"] = p.pop("for_")
        out.append(entry)
    return out
