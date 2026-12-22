"""04c step 4, street: the street joined to the building at each entrance and fire escape.

02a gives each entrance and fire escape an approach point outside. It joins the nearest node outside every room (04b)
within APPROACH_REACH in plan, never a grid point or a door node; that node is linked to the door node (step 3), which
sits on the medial axis through the doorway. A door with no node is linked instead to the nearest point of its room's
medial axis within ENTRY_REACH that is at least as wide as the door. The link is of kind "step", carrying the door's
clear width (as clearance), 02a's step (an untested step counts as none) and the door's id.

    street_links(g, elements) -> ({door: approach node}, [entrance doors]); appends the links to g's edges
    node_clear(nodes, edges): also used by step 5
"""

import math

from graph_file import DIGITS

APPROACH_REACH = 2.5     # m: an entrance's approach point joins the nearest outdoor point this close in plan
ENTRY_REACH = 1.5        # m: the street joins points inside within this of the entrance door
ENTRY_LEVEL = 0.3        # m: ... and within this of the door's foot
ENTRY_AXIS = 0.25        # m: ... on the room's own axis (a point with a link this wide), not a jamb fragment


def node_clear(nodes, edges):
    """[the widest link clearance at each node] (links carry clearance at index 4)."""
    clear = [0.0] * len(nodes)
    for e in edges:
        for n in (e[0], e[1]):
            clear[n] = max(clear[n], e[4])
    return clear


def street_links(g, elements):
    """Step 4: each entrance's and fire escape's approach point linked through its door. Returns ({door: approach
    node}, [entrance doors]); the links are appended to g's edges."""
    nodes, edges = g["nodes"], g["edges"]
    clear = node_clear(nodes, edges)
    door_nodes = {v["node"] for v in g["door_nodes"].values()}
    approach, entrances = {}, []
    for d in elements:
        if d["cls"] not in ("entrance", "fire escape") or not d.get("approach"):
            continue
        ax, ay, az = d["approach"]
        outside = [n for n in range(len(nodes)) if nodes[n][6] is None and n not in door_nodes and nodes[n][4] != "grid"
                   and abs(nodes[n][2] - az) <= 0.6]
        if not outside:
            continue
        near = min(outside, key=lambda n: math.hypot(nodes[n][0] - ax, nodes[n][1] - ay))
        if math.hypot(nodes[near][0] - ax, nodes[near][1] - ay) > APPROACH_REACH:
            continue
        approach[d["id"]] = near
        if d["cls"] == "entrance":
            entrances.append(d["id"])
        door = g["door_nodes"].get(d["id"], {}).get("node")
        if door is not None:                          # the door node is on the medial axis: the street joins it there
            edges.append([near, door, round(math.dist(nodes[near][:3], nodes[door][:3]), DIGITS), "step", round(d["clear"] / 2, DIGITS),
                          round(d.get("step") or 0.0, DIGITS), d["id"]])
            continue
        # No medial link crosses the door: straight to the nearest point of the room's own medial axis. Linking every
        # medial-axis point within ENTRY_REACH gave 89 links on Building A's main entrance, most through the wall
        # (2026-11-30).
        axis = [n for n in range(len(nodes)) if nodes[n][6] == d.get("room") and nodes[n][4] != "grid"
                and abs(nodes[n][2] - d["z"]) <= ENTRY_LEVEL and clear[n] >= ENTRY_AXIS
                and math.hypot(nodes[n][0] - d["x"], nodes[n][1] - d["y"]) <= ENTRY_REACH]
        if not axis:
            continue
        # the nearest point at least as wide as the door (the nearest of all was a 0.58 m branch on Building A, and
        # became the route's narrowest point: N3 met its person there, 0/55); else the widest
        wide = [n for n in axis if clear[n] >= d["clear"] / 2] or [max(axis, key=lambda n: clear[n])]
        inside = min(wide, key=lambda n: math.hypot(nodes[n][0] - d["x"], nodes[n][1] - d["y"]))
        edges.append([near, inside, round(math.dist(nodes[near][:3], nodes[inside][:3]), DIGITS), "step", round(d["clear"] / 2, DIGITS),
                      round(d.get("step") or 0.0, DIGITS), d["id"]])
    return approach, entrances
