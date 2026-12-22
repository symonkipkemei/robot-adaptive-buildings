"""Step 00: the robot classes every later step uses, computed from the robot catalogue (O1 §3).

Reads robot-catalogue.json beside this file (184 robots, each tagged with its class) and the O2 features
catalogue (00-frameworks/building/building-features-catalogue.json, the features and their fit rules), and writes outputs/robot-classes.json: one entry per class, C1 to C7, plus
the probe. Aerial (A) and outdoor (OUT) robots are catalogued but not simulated (O1 §2.2). Every value records where it came from, so a number in a result can be traced to the
robots behind it.

How each value is set (robot-catalogue.md §3: "sizes use the median, steps the minimum, because the
weakest robot is the safe lower bound"):

    width, depth     median of the class's robots that publish it            C2: Jung's reference envelope
    max_step         wheeled classes: Park & Park's 20 mm robot limit         stair classes: class minimum
    max_riser        stair classes: median of the class's published steps     wheeled: 0, they don't climb
    speed            median of the class                                      C3–C7: 1.0 m/s, unsourced (below)
    climbs_stairs,   the class definition (O1 §2)
    lift_access,
    door_access
    finds_destination  how the class finds the door it delivers to: "map" (from the building's graph) or "signs"
                     (reading the unit number on site); assumed "map" for every class: the simulated fleet is given
                     the graph (O2 V5, 2026-11-29)

C3–C7 speed: the prototype's presets used 1.0 m/s with no source recorded, against catalogue medians
of 1.4–3.5 m/s. It is kept, so results stay comparable, and marked "unsourced" in the output.

C6 humanoid: no humanoid in the catalogue publishes a step or a riser (catalogue v1.1), so its climbing
limits are an ASSUMPTION, not a statistic: humanoids are built for human stairs, so C6 is taken to climb
any stair the US residential code allows, a riser of up to 196 mm (IRC R311.7.5.1), and the same step.
Marked "assumed" in the output; it needs a source.

Classes since catalogue v1.1 (Jabi, 2026-11-03): C5 is legged (quadruped) only, C6 humanoid and C7
morphing or hybrid (robots that switch between locomotion modes) are new, and aerial is A, not C6.

The probe is not a robot: the building with no body and generous limits, against which every
robot's failures are explained. Its values are pipeline settings.

Features (user, 2026-11-15): each class also carries "features", one entry for every O2 building feature, keyed by
its id, holding only what is the class's own: its limit, the basis and the source. The feature itself (name, why,
image, unit, and its fit rule: the comparison and the class value it is made from) is defined once, in the O2
features catalogue, built from the framework's §2; renaming or extending a feature happens there. A limit comes from
the class's own value where it has one, else from BASE: a published standard's minimum, taken where the standard's
body (a wheelchair) stands in for a robot's. BASE is null where the standard is about a human body (door height):
no class inherits a person's height. Each entry says its basis, so a result shows what it rests on:

    robot      the class's robots (catalogue medians, minimums, Jung's envelope)
    standard   a published standard: inherited from BASE, or a class value set from one (Park & Park's step,
               C6's assumed riser)
    n/a        the feature doesn't apply to the class (a stair for a class that doesn't climb)
    unknown    it has a fit rule, but neither the class nor BASE has a value: 02d leaves it untested for the class
    missing    the feature has no fit rule yet: the framework hasn't said what a robot must meet

The class's body values above stay as they are: 03's graphs and 12's agents read them.

    python pipeline/00-frameworks/robot/robot_classes.py
"""

import json
import math
import statistics
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))   # pipeline/: pipeline_outputs
from pipeline_outputs import outputs  # noqa: E402

HERE = Path(__file__).parent
CATALOGUE = HERE / "robot-catalogue.json"
OUTPUTS = outputs("00-frameworks/robot")

PARK = "Park & Park (2026): robot threshold <= 20 mm"
JUNG = "Jung et al. (2023): reference envelope 550 x 600 x 1350 mm (O1 reference case)"
UNSOURCED_SPEED = 1.0    # m/s, the prototype's C3-C7 speed; no source recorded
HUMANOID_RISER = 0.196   # m, assumed: the IRC R311.7.5.1 maximum riser, i.e. any stair the US residential code allows

# What each class is, by definition (O1 §2): not statistics.
CLASSES = [
    dict(id="robot.c1", cls="C1", abbr="WB", label="C1 wheeled, no interface", climbs_stairs=False, lift_access="none", door_access="open_only"),
    dict(id="robot.c2", cls="C2", abbr="WA", label="C2 wheeled, lift/door API (Jung reference)", climbs_stairs=False, lift_access="api", door_access="api"),
    dict(id="robot.c3", cls="C3", abbr="WAR", label="C3 wheeled with arm", climbs_stairs=False, lift_access="buttons", door_access="manual"),
    dict(id="robot.c4", cls="C4", abbr="LW", label="C4 wheel-legged", climbs_stairs=True, lift_access="none", door_access="open_only"),
    dict(id="robot.c5", cls="C5", abbr="LQ", label="C5 legged (quadruped)", climbs_stairs=True, lift_access="none", door_access="open_only"),
    dict(id="robot.c6", cls="C6", abbr="LH", label="C6 humanoid", climbs_stairs=True, lift_access="none", door_access="open_only"),
    dict(id="robot.c7", cls="C7", abbr="MH", label="C7 morphing or hybrid", climbs_stairs=True, lift_access="none", door_access="open_only"),
]

PROBE = dict(id="probe", label="geometry only (no body)", width=0.0, depth=0.0, speed=1.2, max_step=0.17,
             climbs_stairs=True, max_riser=0.35, lift_access="buttons", door_access="manual",
             sources=dict(all="pipeline reference, not a robot: every walkable place, used to explain failures"))

ADA = "ADA 2010 Standards"
MARGIN = 0.05             # m, each side of the body (O1 §4.5)
# The fallback for every class, one per feature with a fit rule: (limit, source), or None where no standard stands in.
# Limits in m, a slope as rise over run.
BASE = {
    "D1": (0.815, f"{ADA} §404.2.3: door clear width 32 in (a wheelchair)"),
    "D2": (1.22, f"{ADA} §404.2.4: 48 in in front of a door, front approach, push side (a wheelchair); the swing on the pull side"),
    "P2": (1.525, f"{ADA} §304.3.1: a turning circle 60 in across (a wheelchair), at a door or a dead end"),
    "P1": (0.915, f"{ADA} §403.5.1: accessible route clear width 36 in"),
    "P8": (0.915, f"{ADA} §403.5.1: accessible route clear width 36 in, what furniture must leave"),
    "L3": (1.525, f"{ADA} §304.3.1: a turning circle 60 in across (a wheelchair)"),
    "E4": (1.22, f"{ADA} §404.2.4: 48 in in front of a door, front approach, push side (a wheelchair)"),
    "M2": (1 / 20, f"{ADA} §403.3: walking surface running slope 1:20 (a wheelchair)"),
    "F5": (0.006, f"{ADA} §303.2: a level change up to 1/4 in needs no bevel"),
    "S3": (1.056, f"{ADA} §305.3: clear floor space 30 x 48 in (a wheelchair), turned round a stair's inner corner: "
                  "√((0.762 + 2 x 0.05)² + (1.219 / 2)²)"),
    "S2": (0.254, "IRC R311.7.5.2: tread 10 in, the shallowest a US home stair may have (a climbing robot assumed to "
                  "climb it, as for S1); robots: ANYmal D >= 0.21 m, Spot \"10-11 in. run\""),
    "D6": (22.2, f"{ADA} §404.2.9: an interior door opens with at most 5 lbf, 22.2 N (fire and exterior doors exempt)"),
    "L5": (0.03, "O2 L5: gap between landing and car ≤ 30 mm (robot standard and human code)"),
    "F2": (0.01, "Park & Park (2026): grout and joints ≤ 10 mm"),
    "F4": (0.013, f"{ADA} §302.3: floor openings pass no 1/2 in sphere"),
    "P5": None,                     # ADA's 2.03 m headroom is a standing person's: no robot inherits it
    "S4": None,                      # a stair's code width is set for people passing on it, not for a robot's body
    "S7": None,                     # IBC 1011.6 limits the landing a door may take, for people: no robot value
    "D3": (1.22, f"{ADA} §404.2.6: 48 in between two doors in series, plus the door's swing"),
    "P3": (0.013, f"{ADA} §404.2.5: threshold 1/2 in"),
    "P4": (0.006, f"{ADA} §303.2: a level change up to 1/4 in needs no bevel (at an entrance's door or within a floor)"),
    "S1": (0.196, "IRC R311.7.5.1: riser 196 mm, any stair a US home may have (a climbing robot assumed to climb it)"),
    "M1": (1 / 12, f"{ADA} §405.2: ramp slope 1:12 (a wheelchair)"),
    "P6": None,                     # ADA's 80 in door height is a standing person's: no robot inherits it
}

# The O2 features, each defined once (name, why, image, and its fit rule from the framework's Tested against column).
FEATURES = HERE.parent / "building" / "building-features-catalogue.json"


def known(robots, field):
    """The values of a field the class's robots publish; unknowns (null) are left out."""
    return [r[field] for r in robots if isinstance(r.get(field), (int, float))]


def envelope(spec, robots, version):
    """One class's values, each with its source."""
    n = len(robots)
    sources = {}

    def median(field, digits=2):
        values = known(robots, field)
        sources[field.removesuffix("_m").removesuffix("_mps")] = f"median of {len(values)} of {n} {spec['cls']} robots (catalogue v{version})"
        return round(statistics.median(values), digits)

    out = dict(id=spec["id"], label=spec["label"])
    if spec["cls"] == "C2":
        out["width"], out["depth"] = 0.55, 0.60
        sources["width"] = sources["depth"] = JUNG
    else:
        out["width"], out["depth"] = median("width_m"), median("depth_m")

    if spec["cls"] in ("C1", "C2"):
        out["speed"] = median("speed_mps")
    else:
        out["speed"] = UNSOURCED_SPEED
        median_speed = statistics.median(known(robots, "speed_mps"))
        sources["speed"] = f"unsourced prototype value; catalogue median is {median_speed:.2f} m/s"

    steps = known(robots, "max_step_m")
    if spec["climbs_stairs"] and not steps:
        out["max_step"] = out["max_riser"] = HUMANOID_RISER
        sources["max_step"] = sources["max_riser"] = (f"ASSUMED: none of {n} {spec['cls']} robots publishes a step; "
                                                      "IRC R311.7.5.1 maximum riser 196 mm (any code-compliant home stair)")
    elif spec["climbs_stairs"]:
        out["max_step"] = round(min(steps), 3)
        out["max_riser"] = round(statistics.median(steps), 3)
        sources["max_step"] = f"minimum of {len(steps)} of {n} {spec['cls']} robots, the safe lower bound (catalogue v{version})"
        sources["max_riser"] = f"median step of {len(steps)} of {n} {spec['cls']} robots (catalogue v{version})"
    else:
        out["max_step"], out["max_riser"] = 0.02, 0.0
        sources["max_step"] = PARK
        sources["max_riser"] = "does not climb stairs"

    out |= {k: spec[k] for k in ("climbs_stairs", "lift_access", "door_access")}
    sources["climbs_stairs"] = sources["lift_access"] = sources["door_access"] = "class definition (O1 §2)"
    # A short name the viewer shows (user, 2026-11-30): how it moves first (W wheeled, L legged, M morphing), then
    # what sets it apart (B basic, A API, AR arm; W on wheels, Q quadruped, H humanoid). The id stays C1-C7.
    out["abbr"] = spec.get("abbr")
    out["finds_destination"] = spec.get("finds_destination", "map")
    sources["finds_destination"] = ("assumed: the simulated fleet is given the building's graph, so it finds each front "
                                    "door by map, not by its sign (O2 V5)")

    # Read only by the fit thresholds: None where none of the class's robots publishes it.
    gaps = known(robots, "max_gap_m")
    out["max_gap"] = round(statistics.median(gaps), 3) if gaps else None
    sources["max_gap"] = (f"median of {len(gaps)} of {n} {spec['cls']} robots (catalogue v{version})" if gaps
                          else f"none of {n} {spec['cls']} robots publishes a gap")
    heights, slopes = known(robots, "height_m"), known(robots, "max_slope_deg")
    out["height"] = round(statistics.median(heights), 2) if heights else None
    sources["height"] = (f"median of {len(heights)} of {n} {spec['cls']} robots (catalogue v{version})" if heights
                         else f"none of {n} {spec['cls']} robots publishes a height")
    out["max_slope"] = round(math.tan(math.radians(statistics.median(slopes))), 3) if slopes else None
    sources["max_slope"] = (f"median {statistics.median(slopes):g}° of {len(slopes)} of {n} {spec['cls']} robots, as rise over run "
                            f"(catalogue v{version})" if slopes else f"none of {n} {spec['cls']} robots publishes a slope")
    # No robot publishes a turning radius and no standard gives one for robots (framework §9): from the footprint.
    out["min_tread"] = None                       # no robot catalogue field holds a tread yet (S2)
    sources["min_tread"] = (f"none of {n} {spec['cls']} robots publishes the shallowest tread it climbs (sources: Spot "
                            "\"10-11 in. run\", ANYmal D >= 0.21 m)" if spec["climbs_stairs"] else "does not climb stairs")
    glass = [r["detects_glass"] for r in robots if isinstance(r.get("detects_glass"), bool)]
    out["detects_glass"] = all(glass) if glass else None
    sources["detects_glass"] = (f"{sum(glass)} of {len(glass)} {spec['cls']} robots that publish it detect glass ({len(glass)} of {n} "
                                f"publish it; catalogue v{version})" if glass else f"none of {n} {spec['cls']} robots publishes whether it detects glass")
    forces = known(robots, "push_force_n")
    out["push_force"] = round(statistics.median(forces), 1) if forces else None
    sources["push_force"] = (f"median of {len(forces)} of {n} {spec['cls']} robots (catalogue v{version})" if forces
                             else f"none of {n} {spec['cls']} robots publishes a push force")
    payloads = known(robots, "payload_kg")
    out["payload"] = round(statistics.median(payloads), 1) if payloads else None
    sources["payload"] = (f"median of {len(payloads)} of {n} {spec['cls']} robots (catalogue v{version}); descriptive, no fit "
                          "rule reads it" if payloads else f"none of {n} {spec['cls']} robots publishes a payload")
    out["turning_diameter"] = round(math.hypot(out["width"], out["depth"]), 2)
    sources["turning_diameter"] = (f"derived from the footprint, √(width² + depth²) = √({out['width']:g}² + {out['depth']:g}²): "
                                   "turning on the spot, assumed; no robot publishes one")
    out["turn_radius"] = round(math.hypot(out["width"] + 2 * MARGIN, out["depth"] / 2), 2)
    sources["turn_radius"] = (f"derived from the footprint, turning round a stair's inner corner (a U or an L), a margin "
                              f"each side: √((width + 2 x {MARGIN:g})² + (depth / 2)²) = √({out['width'] + 2 * MARGIN:g}² + "
                              f"{out['depth'] / 2:g}²), its far corners' distance from the corner; assumed, no robot publishes one")
    out["robots"] = n
    out["sources"] = sources
    return out


def from_standard(source):
    """Whether a class value was set from a published standard, not from its robots."""
    return source.startswith(("Park & Park", "ASSUMED"))


def entry(robot, f, margin):
    """{limit, basis, source}: one class's own part of one feature."""
    fid, rule = f["id"], f["fit"]
    if rule is None:
        return dict(limit=None, basis="missing", source="no fit rule defined for this feature yet (O2 §2)")
    value, source = robot.get(rule["from"]), robot["sources"].get(rule["from"], "")
    if rule["kind"] == "ability":
        if rule.get("climbers") and not robot["climbs_stairs"]:
            return dict(limit=None, basis="n/a", source="does not climb stairs")
        key = str(value).lower() if isinstance(value, bool) else value
        passes, fails = rule["passes"].get(key), rule["fails"].get(key)
        if passes is None:
            why = f"{source}" if value is None else f"O2 gives no case for {rule['from']} {key}"
            return dict(limit=None, basis="unknown", source=f"{why}: every kind untested")
        return dict(limit=dict(passes=passes, fails=fails), basis="definition",
                    source=f"{rule['from']} {value} ({source}); a kind not listed is untested")
    if rule["climbers"] and not robot["climbs_stairs"]:
        return dict(limit=None, basis="n/a", source="does not climb stairs")
    if rule["arms"] and robot["door_access"] != "manual":
        return dict(limit=None, basis="n/a", source=f"opens no door by hand (door_access {robot['door_access']})")
    if value is not None:
        how = f"{rule['from']} {value:g}" + (f" + {rule['sides']} x {margin:g} m margin" if rule["sides"] else "")
        return dict(limit=round(value + rule["sides"] * margin, 3), basis="standard" if from_standard(source) else "robot",
                    source=f"{how}: {source}")
    if BASE.get(fid):
        limit, standard = BASE[fid]
        return dict(limit=round(limit, 3), basis="standard", source=f"no class value ({source}); {standard}")
    return dict(limit=None, basis="unknown", source=f"no class value ({source}) and no standard stands in")


def opens_doors(robot):
    """Whether the class opens a door itself (an arm, or the door's API), so it waits outside the leaf's swing."""
    return robot["door_access"] != "open_only"


def thresholds(robot, features, margin):
    """{group: {feature id: {name, op, [plus], limit, basis, source}}} for every O2 feature, grouped and ordered as the
    catalogue has them. name and op are copied from the catalogue so the file reads on its own (user, 2026-11-15); they
    are edited only there, and this rerun carries a change in. plus is what 02d adds per element before comparing (a
    door's swing); a rule's swing for openers only is dropped for a class that needs the door already open."""
    out = {}
    for f in features:
        rule = f["fit"]
        op = None if rule is None else "in" if rule["kind"] == "ability" else rule["op"]
        head, own = dict(name=f["parameter"], op=op), entry(robot, f, margin)
        if rule and rule.get("plus"):
            applies = own["basis"] != "n/a" and (not rule["openers"] or opens_doors(robot))
            head["plus"] = rule["plus"] if applies else None
        out.setdefault(f["group"], {})[f["id"]] = head | own
    return out


def generate(catalogue=CATALOGUE, feature_catalogue=FEATURES):
    data = json.load(open(catalogue))
    features = json.load(open(feature_catalogue))
    with_rule = {f["id"] for f in features["features"] if f["fit"] and f["fit"]["kind"] == "measure"}
    if set(BASE) != with_rule:
        raise SystemExit(f"BASE and the features with a fit rule differ: BASE only {sorted(set(BASE) - with_rule)}, "
                         f"rule only {sorted(with_rule - set(BASE))}. Give every rule a BASE entry (None if no standard stands in).")
    margin = MARGIN
    classes = [envelope(spec, [r for r in data["robots"] if r["class"] == spec["cls"]], data["version"])
               for spec in CLASSES]
    for robot in classes:
        robot["features"] = thresholds(robot, features["features"], margin)
    base = {fid: dict(limit=round(b[0], 3) if b else None, source=b[1] if b else "no standard stands in for a robot")
            for fid, b in BASE.items()}
    return dict(catalogue=catalogue.name, catalogue_version=data["version"], catalogue_date=data["date"],
                features=feature_catalogue.name, features_version=features["framework_version"],
                margin=margin, margin_source="O1 §4.5: side margin each side of the body; clearance = width / 2 + margin",
                base=base, classes=[PROBE] + classes)


if __name__ == "__main__":
    result = generate()
    OUTPUTS.mkdir(parents=True, exist_ok=True)
    json.dump(result, open(OUTPUTS / "robot-classes.json", "w"), indent=1)
    print(f"catalogue v{result['catalogue_version']} ({result['catalogue_date']}) -> {OUTPUTS / 'robot-classes.json'}")
    for c in result["classes"]:
        print(f"  {c['id']:9s} width {c['width']:.2f}  depth {c['depth']:.2f}  speed {c['speed']:.2f}  "
              f"step {c['max_step'] * 1000:3.0f} mm  stairs {str(c['climbs_stairs']):5s}  riser {c['max_riser'] * 1000:3.0f} mm"
              + (f"  ({c['robots']} robots)" if "robots" in c else ""))
        if "features" in c:
            every = {fid: e for group in c["features"].values() for fid, e in group.items()}
            judged = {fid: e for fid, e in every.items() if e["basis"] != "missing"}
            print(f"            {len(every) - len(judged)} features with no fit rule; "
                  + "  ".join(f"{fid} {e['basis'] if e['limit'] is None else 'passes ' + '/'.join(e['limit']['passes']) if isinstance(e['limit'], dict) else format(e['limit'], 'g')}"
                              + ("*" if e["basis"] == "standard" else "") for fid, e in judged.items()))
    print("  * from a standard, not the class's robots")
