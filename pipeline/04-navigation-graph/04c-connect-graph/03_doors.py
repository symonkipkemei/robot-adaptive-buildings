"""04c step 3, doors: each door found on the medial axis, and one door node put on the link that crosses it.

A doorway holds only the medial axis (04a puts no grid in one), so only medial links (kinds floor, step, stair) can
pass a door. Such a link that doesn't stay inside one room (04b) passes the nearest door at its height (within
DOOR_LEVEL) whose centre lies within half the door's overall width, and at least MIN_DOOR_REACH, of it: it takes the
door's id. Then one node per door, of kind "door", goes on the medial link that crosses it, split at its point nearest
the door's centre: A-B becomes A-door-B along the same line (no bend, no length added). Nothing is rerouted (user,
2026-12-06): the medial axis already runs through every doorway at its narrowest point. Every route between two rooms
passes the door node, and closing a door means removing it.

    label_doors(nodes, edges, doors) -> {door id: links through it}; adds the door field to every link
    insert_door_nodes(nodes, edges, doors) -> {door id: {node, links}}
"""

from graph_file import DIGITS
from shapely.geometry import LineString, Point

DOOR_LEVEL = 0.5         # m: a link through a door starts within this of the door's foot
MIN_DOOR_REACH = 0.3     # m: a door's opening counts at least this far from its centre, in plan
MEDIAL = ("floor", "step", "stair")     # link kinds of the medial axis and its joins; the rest (grid, stitch) never pass a door


def door_of(a, b, doors):
    """The id of the door the link from a to b passes through, or None."""
    link = LineString([a[:2], b[:2]])
    near = [(link.distance(Point(d["x"], d["y"])), d["id"]) for d in doors
            if abs(min(a[2], b[2]) - d["z"]) < DOOR_LEVEL
            and link.distance(Point(d["x"], d["y"])) <= max(d["overall"] / 2, MIN_DOOR_REACH)]
    return min(near)[1] if near else None


def label_doors(nodes, edges, doors):
    """Adds the door field to every link: the door a medial link leaving a room passes, else None. Nodes carry 04b's
    room at index 6. Returns {door id: the number of links through it}, for every door of spaces.json."""
    per_door = {d["id"]: 0 for d in doors}
    for e in edges:
        a, b = e[0], e[1]
        inside_one_room = nodes[a][6] is not None and nodes[a][6] == nodes[b][6]
        door = None if inside_one_room or e[3] not in MEDIAL else door_of(nodes[a], nodes[b], doors)
        if door:
            per_door[door] += 1
        e.append(door)
    return per_door


def insert_door_nodes(nodes, edges, doors):
    """One node per door on the medial link that crosses it.

    Of the links labelled with the door, those at least half as wide as the widest (not a jamb fragment), the one
    passing nearest the door's centre is split at its point nearest the centre, both halves with the link's clearance
    and their share of its rise. A door no medial link crosses gets no node. nodes and edges are changed in place.
    Returns {door id: {node, links: the links labelled with it}}.
    """
    through = {}
    for k, e in enumerate(edges):
        if e[-1]:
            through.setdefault(e[-1], []).append(k)
    added = {}
    for door_id, ks in through.items():
        d = doors[door_id]
        centre = Point(d["x"], d["y"])
        widest = max(edges[k][4] for k in ks)
        line = lambda k: LineString([nodes[edges[k][0]][:2], nodes[edges[k][1]][:2]])
        k = min((k for k in ks if edges[k][4] >= widest / 2), key=lambda k: line(k).distance(centre))
        a, b, length, kind, clearance, rise = edges[k][:6]
        link = line(k)
        t = link.project(centre, normalized=True) if link.length else 0.0
        p = link.interpolate(t, normalized=True)
        n = len(nodes)
        z = nodes[a][2] + t * (nodes[b][2] - nodes[a][2])
        nodes.append([round(p.x, DIGITS), round(p.y, DIGITS), round(z, DIGITS), nodes[a][3], "door", "", None, door_id])
        edges[k] = [a, n, round(length * t, DIGITS), kind, clearance, round(rise * t, DIGITS), door_id]
        edges.append([n, b, round(length * (1 - t), DIGITS), kind, clearance, round(rise * (1 - t), DIGITS), door_id])
        added[door_id] = dict(node=n, links=len(ks) + 1)
    return added
