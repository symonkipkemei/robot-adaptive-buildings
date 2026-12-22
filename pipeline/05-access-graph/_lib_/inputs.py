"""Step 05's inputs: where each earlier step's output is, how to read it, and the indexes every step uses.

The one place 05 reads 00, 03 and 04, so no two steps can read an input differently. load(case) reads one case once.

    00  robot-classes.json          capabilities: climbs_stairs, lift_access
    00  building-features-catalogue  each feature's role (passage, doorstep, flag) and directional
    03  knowledge-graph.v5.json      zones, elements, bot:adjacentElement, elt:frontDoor, rr:Check
    04c graphs/building.json         the navigation graph: nodes (room per node), links, door nodes, the street, lifts
    04d class-network.json           per robot type and link: usable, or the cause
"""

import json
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

STEP = Path(__file__).resolve().parents[1]                     # 05-access-graph/
FEATURES_DIR = STEP.parent                                      # features/
sys.path.insert(0, str(FEATURES_DIR))                           # pipeline_outputs
from pipeline_outputs import outputs  # noqa: E402

ROBOT_CLASSES = outputs("00-frameworks/robot") / "robot-classes.json"
CATALOGUE = FEATURES_DIR / "00-frameworks" / "building" / "building-features-catalogue.json"
KNOWLEDGE = outputs("03-knowledge-graph")
NAVIGATION = outputs("04-navigation-graph/04c-connect")
CLASSIFIED = outputs("04-navigation-graph/04d-classify")
OUTPUTS = outputs("05-access-graph")

KG_FILE = "knowledge-graph.v5.json"
GRAPH_FILE = "access-graph.v4.json"


def read(path):
    """The parsed JSON at path; exits with the step to run when it's missing."""
    if not path.exists():
        step = path.relative_to(outputs("")).parts[0]
        sys.exit(f"{path} not found: run step {step} for this case first (see README.md).")
    return json.loads(path.read_text())


def cases(selected):
    """[case] to build: the ones named, else every case with a v5 knowledge graph and a 04d class network (the last
    two inputs written)."""
    known = sorted(p.name for p in CLASSIFIED.iterdir()
                   if (p / "class-network.json").exists() and (KNOWLEDGE / p.name / KG_FILE).exists())
    unknown = [c for c in selected if c not in known]
    if unknown:
        sys.exit(f"no v5 knowledge graph or 04d class network for {unknown}: run 03 knowledge_graph_service.py and "
                 f"04a-04d on them first. Known cases: {known}")
    return selected or known


def bare(kg_id):
    """A knowledge-graph id without its type prefix: space/R30 -> R30, stair/#505 -> #505, site -> site."""
    return kg_id.split("/", 1)[1] if "/" in kg_id else kg_id


@dataclass
class Inputs:
    """One case's inputs, read once, with the indexes the steps share."""
    case: str
    kg: dict
    nav: dict
    network: dict
    robot_types: dict                    # C1 -> {climbs_stairs, lift_access, ...} from 00
    roles: dict                          # feature -> passage | doorstep | flag
    directional: dict                    # feature -> bool
    node: dict = field(default_factory=dict)            # knowledge-graph id -> node
    zone_of: dict = field(default_factory=dict)         # space id -> zone id (a flat, or the common parts)
    storey_of: dict = field(default_factory=dict)       # space or element id -> storey name
    adjacent: dict = field(default_factory=lambda: defaultdict(list))   # element id -> [space id or site]
    front_of: dict = field(default_factory=dict)        # front door id -> flat zone id
    checks: dict = field(default_factory=lambda: defaultdict(list))     # element or space id -> [(feature, type, verdict, from)]


def load(case):
    """Inputs for case. Raises RuntimeError when the robot types in the knowledge graph and in 00 disagree."""
    kg = read(KNOWLEDGE / case / KG_FILE)
    catalogue = [f for f in read(CATALOGUE)["features"] if "id" in f]
    classes = read(ROBOT_CLASSES)["classes"]
    robot_types = {c["id"].split(".", 1)[1].upper(): c for c in classes if c["id"] != "probe"}   # robot.c1 -> C1
    i = Inputs(case=case, kg=kg, nav=read(NAVIGATION / case / "graphs" / "building.json"),
               network=read(CLASSIFIED / case / "class-network.json"), robot_types=robot_types,
               roles={f["id"]: f["role"] for f in catalogue},
               directional={f["id"]: bool(f.get("directional")) for f in catalogue})
    i.node = {n["id"]: n for n in kg["nodes"]}

    check = defaultdict(dict)
    for e in kg["edges"]:
        s, t, kind = e["source"], e["target"], e["type"]
        if kind == "bot:hasSpace" and s.startswith("storey/"):
            i.storey_of[t] = i.node[s]["name"]
        elif kind == "bot:containsElement" and s.startswith("storey/"):
            i.storey_of[t] = i.node[s]["name"]
        elif kind == "bot:hasSpace" and s.startswith("zone/"):
            i.zone_of[t] = s
        elif kind == "bot:adjacentElement":
            i.adjacent[t].append(s)
        elif kind == "elt:frontDoor":
            i.front_of[t] = s
        elif kind == "rr:feature":
            check[s]["feature"] = bare(t)
        elif kind == "rr:robotType":
            check[s]["type"] = bare(t)
        elif kind in ("rr:element", "rr:space"):
            check[s]["on"] = t
        elif kind == "rr:approachedFrom":
            check[s]["from"] = t
    for cid, c in check.items():
        i.checks[c["on"]].append((c["feature"], c["type"], i.node[cid]["verdict"], c.get("from")))

    in_kg = {c["type"] for c in check.values()}
    if in_kg != set(robot_types):
        # A gate: a type with checks but no capabilities (or the reverse) would be judged on half its limits.
        raise RuntimeError(f"{case}: robot types in the knowledge graph {sorted(in_kg)} and in 00 "
                           f"{sorted(robot_types)} differ: rerun 03 after 00 changed")
    return i
