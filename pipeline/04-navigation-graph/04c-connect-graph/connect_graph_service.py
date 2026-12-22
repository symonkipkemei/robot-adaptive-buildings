"""04c connect graph: joins 04a's levels into one building graph, and the building to the street.

    01_steps.py    step 1  split levels on one storey joined where they meet ("step" links)
    02_stairs.py   step 2  a node per tread and landing, linked up each flight, its ends joined to the medial axis
    03_doors.py    step 3  each door found on the medial links through it, and a door node put on the one that crosses it
    04_street.py   step 4  each entrance's and fire escape's approach point linked to its door node
    05_lifts.py    step 5  each lift's stops joined across the storeys ("lift" links)

Everything joins the medial axis, never the grid: the medial axis is the part always connected and through every
narrowest point. Steps 3-5 read the rooms 04b gave each node; the treads and landings of step 2 take theirs as they
are added (04b's 01_rooms), the door nodes none (a doorway is between rooms).

Reads 04b's 04b-label/<case>/graphs/building.json, 01's spatial/spaces.json, 02a's elements.json and 00's classes.
Writes 04c-connect/<case>/graphs/building.json: nodes [x, y, z, storey, kind, group, room, door] (kind "floor" for
the medial axis, "grid", "tread", "landing", "door"), links [a, b, length, kind, clearance, rise, door, lift] (kind
"floor", "grid", "stitch", "step", "stair", "lift"), "door_nodes", "medial_edges" (the links after it are the street's
and the lifts'), "approach", "entrances" and "lifts"; and 04c-connect/<case>/summary.json (counts, the links through
each door, and the storeys each class reaches by 04d's limits).

    python connect_graph_service.py [case ...]     # default: every case 04b labelled
"""

import json
import sys
from importlib import import_module
from pathlib import Path

import networkx as nx
from shapely.geometry import shape

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))                               # the steps, numbered, so imported by name
sys.path.insert(0, str(HERE.parent))                        # 04-navigation-graph/: graph_file, the file format
sys.path.insert(0, str(HERE.parent / "04b-label-graph"))    # 04b's step 1: the rooms of the nodes added here
sys.path.insert(0, str(HERE.parent / "04d-classify-graph")) # 04d's step 1: the class limits, for the summary only
sys.path.insert(0, str(HERE.parents[1]))                   # pipeline/: pipeline_outputs
from graph_file import Graph, k_arg, k_file  # noqa: E402
from pipeline_outputs import outputs  # noqa: E402

steps_step, stairs_step, doors_step, street_step, lifts_step = (
    import_module(m) for m in ("01_steps", "02_stairs", "03_doors", "04_street", "05_lifts"))
rooms_step, limits_step = import_module("01_rooms"), import_module("01_limits")

INPUTS = outputs("04-navigation-graph/04b-label")
SPACES = outputs("01-building-data/shared/data-assets")
ELEMENTS = outputs("02-building-analysis/02a-element-classification")
CLASSES = outputs("00-frameworks/robot") / "robot-classes.json"
OUTPUTS = outputs("04-navigation-graph/04c-connect")


def unpack(g):
    """04a's "levels" and "stair_faces", taken out of g and read: (levels [{z, storey, ids: medial-axis node ids,
    polys: scope pieces}], faces [{z, storey, kind, group, poly, at}])."""
    levels = [dict(z=L["z"], storey=L["storey"], ids=L["axis"], polys=[shape(p) for p in L["scope"]]) for L in g.pop("levels")]
    faces = [dict(z=f["z"], storey=f["storey"], kind=f["kind"], group=f["group"], poly=shape(f["outline"]), at=f["at"])
             for f in g.pop("stair_faces")]
    return levels, faces


def connect(g, spaces, elements, classes):
    """04b's graph g joined: steps, stairs, door nodes, the street, lifts (steps 1-5), in place. Returns a summary."""
    levels, faces = unpack(g)
    graph = Graph(g["nodes"], g["edges"])
    steps = steps_step.add_steps(graph, levels)                                                         # 1 steps
    flights, ends = stairs_step.add_stairs(graph, faces, levels, rooms_step.room_finder(spaces["rooms"]))   # 2 stairs
    per_door = doors_step.label_doors(g["nodes"], g["edges"], spaces["doors"])                         # 3 doors
    g["door_nodes"] = doors_step.insert_door_nodes(g["nodes"], g["edges"], {d["id"]: d for d in spaces["doors"]})
    g["edge_fields"] = g["edge_fields"] + ["door"]
    g["medial_edges"] = len(g["edges"])
    g["approach"], g["entrances"] = street_step.street_links(g, elements)                             # 4 street
    need = max(c["width"] for c in classes["classes"] if c["id"] != "probe") / 2 + classes["margin"]
    g["lifts"] = lifts_step.add_lifts(g, elements, need, spaces)                                             # 5 lifts
    g["edge_fields"] = g["edge_fields"] + ["lift"]
    return dict(step_links=steps, stair_links=flights, stair_ends_joined=ends, stair_groups=len({f["group"] for f in faces}),
                door_nodes=len(g["door_nodes"]), entrances=g["entrances"], street_links=len(g["approach"]),
                lifts=[(L["name"], len(L["stops"])) for L in g["lifts"]],
                doors={d["id"]: dict(clear=d["clear"], rooms=d["rooms"], links=per_door[d["id"]], node=d["id"] in g["door_nodes"])
                       for d in spaces["doors"]})


def reach_by_class(g, classes):
    """Per class, the storeys in the largest piece of the graph it can use by its limits alone (04d's step 1)."""
    storeys = {}
    for c in classes["classes"]:
        if not c["width"]:
            continue
        G = nx.Graph()
        for e in g["edges"]:
            if limits_step.rule(e, c, classes["margin"]) is None:
                G.add_edge(e[0], e[1])
        main = max(nx.connected_components(G), key=len) if G.number_of_nodes() else set()
        storeys[c["id"].split(".")[-1].upper()] = sorted({str(g["nodes"][n][3]) for n in main})
    return storeys


def run(case, k=None):
    """Connects `case`'s labelled graph (built at k, None the default) and writes it and its summary; returns the
    summary."""
    g = json.load(open(INPUTS / case / "graphs" / k_file("building.json", k)))
    spaces = json.load(open(SPACES / case / "spatial" / "spaces.json"))
    elements = json.load(open(ELEMENTS / case / "elements.json"))["doors"] if (ELEMENTS / case / "elements.json").exists() else []
    classes = json.load(open(CLASSES))
    summary = dict(case=case) | connect(g, spaces, elements, classes)
    summary |= dict(nodes=len(g["nodes"]), edges=len(g["edges"]), storeys=reach_by_class(g, classes))
    target = OUTPUTS / case / "graphs"
    target.mkdir(parents=True, exist_ok=True)
    json.dump(g, open(target / k_file("building.json", k), "w"))
    json.dump(summary, open(OUTPUTS / case / k_file("summary.json", k), "w"), indent=1)
    return summary


if __name__ == "__main__":
    k, args = k_arg(sys.argv[1:])
    cases = args or sorted(p.name for p in INPUTS.iterdir() if (p / "graphs" / k_file("building.json", k)).exists())
    if not cases:
        sys.exit(f"No graphs in {INPUTS}: run 04b label_graph_service.py first.")
    for case in cases:
        if not (INPUTS / case / "graphs" / k_file("building.json", k)).exists():
            sys.exit(f"No labelled graph for {case}: run 04b label_graph_service.py on it first (with the same --k).")
        s = run(case, k)
        print(f"{case}: {s['nodes']} nodes, {s['edges']} links; {s['step_links']} step links, {s['stair_links']} stair links "
              f"({s['stair_ends_joined']} ends joined, {s['stair_groups']} flights), {s['door_nodes']} door nodes, "
              f"street at {s['street_links']} doors (entrances {s['entrances']}), lifts {s['lifts']}")
        print("  storeys each class reaches by its limits:", {c: len(v) for c, v in s["storeys"].items()})
        print(f"  -> {OUTPUTS / case}")
