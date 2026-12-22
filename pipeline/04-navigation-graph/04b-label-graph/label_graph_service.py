"""04b label graph: gives every node of 04a's graph the room it stands in.

    01_rooms.py    step 1  each node's room: the smallest room whose footprint covers it, at its height

Doors are not labelled here: a doorway holds only the medial axis (04a), so 04c's 03_doors finds the medial links
through each door and puts the door node on them. Labelling comes before connecting because 04c's doors, street and
lifts read the rooms; the nodes 04c adds (treads, landings, door nodes) take their room there, from step 1.

Reads 04a's 04a-build/<case>/graphs/building.json and 01's spatial/spaces.json. Writes
04b-label/<case>/graphs/building.json: 04a's graph, its nodes with two more fields, room (its id, or None) and door
(None until 04c puts a door node in). 04a's "levels" and "stair_faces" pass through for 04c.

    python label_graph_service.py [case ...]     # default: every case 04a built
"""

import json
import sys
from collections import Counter
from importlib import import_module
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))                               # the steps, numbered, so imported by name
sys.path.insert(0, str(HERE.parent))                        # 04-navigation-graph/: graph_file, the file format
sys.path.insert(0, str(HERE.parents[1]))                   # pipeline/: pipeline_outputs
from graph_file import k_arg, k_file  # noqa: E402
from pipeline_outputs import outputs  # noqa: E402

rooms_step = import_module("01_rooms")

INPUTS = outputs("04-navigation-graph/04a-build")
SPACES = outputs("01-building-data/shared/data-assets")
OUTPUTS = outputs("04-navigation-graph/04b-label")


def label(g, rooms):
    """04a's graph g with each node's room, and a door field for 04c: nodes [..., room, door]."""
    room_at = rooms_step.room_finder(rooms)                                                    # 1 rooms
    nodes = [[*n, room_at(n[0], n[1], n[2]), None] for n in g["nodes"]]
    return g | dict(nodes=nodes, node_fields=g["node_fields"] + ["room", "door"])


def run(case, k=None):
    """Labels `case`'s graph (04a's run at k, None the default) and writes it; returns a summary."""
    spaces = json.load(open(SPACES / case / "spatial" / "spaces.json"))
    g = label(json.load(open(INPUTS / case / "graphs" / k_file("building.json", k))), spaces["rooms"])
    target = OUTPUTS / case / "graphs"
    target.mkdir(parents=True, exist_ok=True)
    json.dump(g, open(target / k_file("building.json", k), "w"))
    per_room = Counter(n[6] for n in g["nodes"] if n[6] is not None)
    return dict(case=case, nodes=len(g["nodes"]), nodes_in_a_room=sum(per_room.values()), rooms_with_nodes=len(per_room),
                rooms=len(spaces["rooms"]), path=str(target / k_file("building.json", k)))


if __name__ == "__main__":
    k, args = k_arg(sys.argv[1:])
    cases = args or sorted(p.name for p in INPUTS.iterdir() if (p / "graphs" / k_file("building.json", k)).exists())
    if not cases:
        sys.exit(f"No graphs in {INPUTS}: run 04a build_graph_service.py first.")
    for case in cases:
        if not (INPUTS / case / "graphs" / k_file("building.json", k)).exists():
            sys.exit(f"No graph for {case}: run 04a build_graph_service.py on it first (with the same --k).")
        if not (SPACES / case / "spatial" / "spaces.json").exists():
            sys.exit(f"No spaces.json for {case}: run 01's export_assets.py on it first.")
        s = run(case, k)
        print(f"{case}: {s['nodes_in_a_room']} of {s['nodes']} nodes in {s['rooms_with_nodes']} of {s['rooms']} rooms")
        print(f"  -> {OUTPUTS / case}")
