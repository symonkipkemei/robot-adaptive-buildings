"""The class network: for every link of the navigation graph and every robot class, usable or not, and why not.

Step 04d, the last of the navigation graph's four substeps (04a build, 04b label, 04c connect, 04d classify). One answer to
"can this class use this link?", read by everything after it (05's access graph, 06's simulation, 07's certificate, the
viewer). Until 2026-11-29 it was answered four times, each slightly differently: by the access step (body, step, riser),
13 (the same plus lifts), 15 (02d's verdicts on top) and the viewer's overlay (door clear width).

    04c's graph  (each link: clearance, rise, kind, the door it passes)  ─┐
    00 classes  (width, step, riser, climbs, lift access)               ├─>  per class, per link: a cause, or none
    03's v5 knowledge graph (02d's verdict per element, class and feature) ─┘

Two steps, the first answer kept:

    01_limits.py   step 1  the link's own measures against the class (O1): lift, body, stair, step
    02_passage.py  step 2  the building's checks on what the link passes (O2, through 07): its door, its stair, its
                           rooms; a front door's doorstep failures kept apart

A front door's own passage failures are kept with the cause's element, so a delivery to that door can lift them (the
robot stops there; a 120 mm threshold doesn't stop a delivery to it), and its DOORSTEP failures (room to wait in front
of it) are kept apart, to apply only when it is the destination.

Turning (P2) is not here: 13 simulates it. P5 (headroom) isn't either: 02d measures it under the half-landing, not
on the flight a robot climbs.

Also checks the layers join: the knowledge graph's rooms and doors found on the graph, by id (a smell, not a gate: a
room with no medial point is one the free floor never reached, such as a cupboard under the body's clearance).

Reads 04c's graph, 03's knowledge-graph.v5.json and 00's classes. Writes 04d-classify/<case>/class-network.json:
{classes, causes: [{text, element, feature, kind}], network: {class: [cause index per link, -1 usable]},
directed: {class: {link: [cause a to b, cause b to a]}}, stair_of: {link: stair ref}, doorstep: {door: {class: [failure]}}}.

A link's cause in network holds whichever way it is crossed. A directional check (rr:approachedFrom) counts only on
the link that enters the doorway from the room it was approached from, crossed from that room; a doorway is a chain of
medial links, the inner ones in no room. directed holds each link whose cause depends on the way it is crossed.

    python classify_graph_service.py [case ...]     # default: every case 04c connected
"""

import json
import sys
from importlib import import_module
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))                               # the steps, numbered, so imported by name
sys.path.insert(0, str(HERE.parent))                        # 04-navigation-graph/: graph_file, the file format
sys.path.insert(0, str(HERE.parents[1]))                   # pipeline/: pipeline_outputs, frameworks
from graph_file import k_arg, k_file  # noqa: E402
from pipeline_outputs import outputs  # noqa: E402
from frameworks import ROBOT_CLASSES, roles  # noqa: E402

limits_step, passage_step = (import_module(m) for m in ("01_limits", "02_passage"))

INPUTS = outputs("04-navigation-graph/04c-connect")
KG = outputs("03-knowledge-graph")
KG_FILE = "knowledge-graph.v5.json"
CLASSES = ROBOT_CLASSES
OUTPUTS = outputs("04-navigation-graph/04d-classify")

PASSAGE, DOORSTEP = roles("passage"), roles("doorstep")


def short(cid):
    return cid.split(".")[1].upper()


def build(case, k=None):
    """The class network of `case` (its graph built at k, None the default): every link's cause per class (step 1,
    then step 2), and the joins check."""
    g = json.load(open(INPUTS / case / "graphs" / k_file("building.json", k)))
    kg = json.load(open(KG / case / KG_FILE))
    rc = json.load(open(CLASSES))
    classes = [c for c in rc["classes"] if c["id"] != "probe"]
    stair_of = passage_step.stairs_of(g, kg)
    room = [n[6] for n in g["nodes"]]
    passage, doorstep = passage_step.failures(kg, set(PASSAGE)), passage_step.failures(kg, set(DOORSTEP))
    causes, index = [], {}

    def cause(text, element=None, feature=None, kind="body"):
        key = (text, element, feature, kind)
        if key not in index:
            index[key] = len(causes)
            causes.append(dict(text=text, element=element, feature=feature, kind=kind))
        return index[key]

    def passage_cause(fail):
        if not fail:
            return -1
        el, (f, val, exp, _side) = fail
        return cause(f"{f} at {el} ({val} vs {exp})", el, f, "passage")

    network, directed = {}, {}
    for cls in classes:
        cid, row, ways = cls["id"], [], {}
        for k, e in enumerate(g["edges"]):
            why = limits_step.rule(e, cls, rc["margin"])                                         # 1 limits
            if why:
                row.append(cause(why))
                continue
            row.append(passage_cause(passage_step.passage_failure(e, k, short(cid), stair_of, room, passage)))   # 2 passage
            if row[-1] >= 0:
                by_way = [passage_cause(passage_step.passage_failure(e, k, short(cid), stair_of, room, passage, x)) for x in e[:2]]
                if by_way != [row[-1]] * 2:
                    ways[k] = by_way
        network[short(cid)], directed[short(cid)] = row, ways
    kg_rooms = {passage_step.bare(n["id"]) for n in kg["nodes"] if n["type"] == "bot:Space"}
    kg_doors = {passage_step.bare(n["id"]) for n in kg["nodes"] if n["type"] == "elt:Door"}
    joins = dict(rooms=dict(in_kg=len(kg_rooms), on_graph=len(kg_rooms & set(room)), missing=sorted(kg_rooms - set(room))),
                 doors=dict(in_kg=len(kg_doors), on_graph=len(kg_doors & set(g["door_nodes"])), missing=sorted(kg_doors - set(g["door_nodes"]))))
    return dict(case=case, classes={short(c["id"]): c["id"] for c in classes}, filter=dict(passage=PASSAGE, doorstep=DOORSTEP), joins=joins,
                causes=causes, network=network, directed=directed, stair_of=stair_of,
                doorstep={el: {c: [dict(feature=f, value=v, expected=x) for f, v, x in dict.fromkeys(fl[:3] for fl in fs)]
                               for c, fs in per.items()}
                          for el, per in doorstep.items()})


def main():
    k, args = k_arg(sys.argv[1:])
    cases = args or sorted(p.name for p in INPUTS.iterdir() if (p / "graphs" / k_file("building.json", k)).exists()
                                   and (KG / p.name / KG_FILE).exists())
    if not cases:
        sys.exit(f"No connected graphs in {INPUTS}: run 03's knowledge_graph_service.py and 04c connect_graph_service.py first.")
    for case in cases:
        if not (KG / case / KG_FILE).exists():
            sys.exit(f"No knowledge graph for {case}: run 03's knowledge_graph_service.py on it first.")
        net = build(case, k)
        (OUTPUTS / case).mkdir(parents=True, exist_ok=True)
        (OUTPUTS / case / k_file("class-network.json", k)).write_text(json.dumps(net, separators=(",", ":")))
        n = len(next(iter(net["network"].values())))
        print(f"{case}: {n:,} links; usable per class " + ", ".join(f"{c} {sum(i < 0 for i in row):,}" for c, row in net["network"].items())
              + f"; {sum(c['kind'] == 'passage' for c in net['causes'])} passage causes; "
              f"{net['joins']['rooms']['on_graph']}/{net['joins']['rooms']['in_kg']} rooms, "
              f"{net['joins']['doors']['on_graph']}/{net['joins']['doors']['in_kg']} doors join by id")


if __name__ == "__main__":
    main()
