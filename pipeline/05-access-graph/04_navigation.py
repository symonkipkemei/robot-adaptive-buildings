"""05 step 4, navigation: what the navigation graph (04c, marked by 04d) adds (definition §6).

    witness   each element node: a door node on the navigation graph (04c's door_nodes), the links of its stair
              (04d's stair_of), or a lift's stops or an opening's link ends (04c, taken in step 2). None: reported noWitness and KEPT, since the navigation graph covers the common parts
              only and its modelling choices must not decide access (Building A: the flats' own street doors)
    parts     per robot type, the parts of each space the type can move between: navigation nodes of one room joined
              by links usable for the type. Each arc between a space and an element meets one part (part 0 the largest)
    metres    per robot type, the shortest way from the street to each front door's node on the usable links;
              written to build.metres for step 5, which keeps it for round-trip flats

    add(build)
"""

import heapq
import math
from collections import Counter, defaultdict

from _lib_.inputs import bare


def add(b):
    nav, net, g = b.inputs.nav, b.inputs.network, b.g
    room_at = nav["node_fields"].index("room")
    room = [n[room_at] for n in nav["nodes"]]
    links = [(e[0], e[1], e[2]) for e in nav["edges"]]                      # a, b, length (m)
    adj = defaultdict(list)
    for k, (a, c, _) in enumerate(links):
        adj[a].append((c, k))
        adj[c].append((a, k))
    stair_links = defaultdict(list)
    for k, ref in net["stair_of"].items():
        stair_links[ref].append(int(k))
    door_node = {d: v["node"] for d, v in nav["door_nodes"].items()}

    # witness, and per (element, space) the navigation nodes where the element meets the space
    anchors = {}
    for e in b.elements():
        d = g.nodes[e]
        if d["type"] in ("door", "front") and e in door_node:
            here = [m for m, _ in adj[door_node[e]]]
        elif d["type"] == "stair" and e in stair_links:
            here = [n for k in stair_links[e] for n in links[k][:2]]
        elif d["type"] in ("lift", "opening"):
            here = list(d.get("stops", []))                   # from the navigation graph: its stops or ends (step 2)
        else:
            here = []
        d["witness"] = bool(here)
        if not here:
            b.report("noWitness", "no door node or stair links on the navigation graph; kept", element=e)
        for z in g.predecessors(e):
            if g.nodes[z]["type"] == "space":
                anchors[(e, z)] = [n for n in here if room[n] == z]

    fronts = {e for e in b.elements() if g.nodes[e]["type"] == "front"}
    for t in b.types:
        part = space_parts(room, links, net["network"][t])
        counts = Counter((room[n], p) for n, p in part.items())
        for z in b.zones("space"):
            n_parts = len({p for (r, p) in counts if r == z})
            if n_parts:
                g.nodes[z].setdefault("parts", {})[t] = n_parts
        for (e, z), nodes in anchors.items():
            on = [part[n] for n in nodes if n in part]
            if on:                                  # none: the element meets the space only where the type can't stand
                p = min(on)
                g.edges[z, e].setdefault("part", {})[t] = p
                g.edges[e, z].setdefault("part", {})[t] = p
        b.metres[t] = street_to_front_doors(nav, net, adj, links, t, door_node, fronts)


def space_parts(room, links, usable):
    """{node: part} for each navigation node in a room with a usable link inside it: the parts of each room the type
    can move between, numbered by size (0 the largest). usable[k] is -1 when link k is usable (04d).

    A node with no usable link is a point the type can't stand on (too near a wall for its width), not a part: counted,
    each was a part of one, and Building A's R30 had 217 parts for C1 instead of 2 (245 and 9 nodes)."""
    parent = {}

    def find(x):
        while parent.setdefault(x, x) != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    for k, (a, c, _) in enumerate(links):
        if room[a] is not None and room[a] == room[c] and usable[k] < 0:
            parent[find(a)] = find(c)
    root = {n: find(n) for n in list(parent)}
    size = Counter((room[n], r) for n, r in root.items())
    order = defaultdict(list)
    for (rm, r), s in sorted(size.items(), key=lambda kv: -kv[1]):
        order[rm].append(r)
    rank = {(rm, r): i for rm, rs in order.items() for i, r in enumerate(rs)}
    return {n: rank[(room[n], r)] for n, r in root.items()}


def street_to_front_doors(nav, net, adj, links, t, door_node, fronts):
    """{front door: metres} from the street approach points to each door node over links usable for type t.

    A link closed only by a front door's own passage check is allowed: the robot stops at that door, it doesn't go
    through it (04d's rule, which its readers apply). It can't lead past the door either, since the navigation graph
    has no nodes inside flats."""
    usable, causes = net["network"][t], net["causes"]

    def ok(k):
        i = usable[k]
        return i < 0 or (causes[i]["kind"] == "passage" and causes[i]["element"] in fronts)
    dist = {s: 0.0 for s in nav["approach"].values()}
    heap = [(0.0, s) for s in dist]
    heapq.heapify(heap)
    while heap:
        d, n = heapq.heappop(heap)
        if d > dist.get(n, math.inf):
            continue
        for m, k in adj[n]:
            if ok(k) and d + links[k][2] < dist.get(m, math.inf):
                dist[m] = d + links[k][2]
                heapq.heappush(heap, (dist[m], m))
    return {door: round(dist[door_node[door]], 1) for door in fronts if door in door_node and door_node[door] in dist}
