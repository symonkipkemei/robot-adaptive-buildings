"""05 step 5, results: what each robot type's graph adds up to (definition §5).

    reach                  flats with a route from the site over usable nodes and arcs
    return                 flats with a route back to the site
    roundTrip, oneWay      reach and return; reach less return (in, and trapped)
    roundTripCertain       round trip with every Unknown check as a fail
    singlePointsOfFailure  each element or space whose removal takes flats out of the round trip, with those flats
    depth                  per round-trip flat, elements crossed there and back: the number of interactions
    metres                 per round-trip flat, street to front door on the navigation graph (step 4)
    fewestFixes            per flat not in the round trip, the fewest failing nodes and arcs on a way there and back

A route never passes through a flat. A space a type can't cross whole is one node per part (id@part); an arc whose end
in a split space is unknown (its element has no witness) meets every part, so a missing witness never closes a route.
Leaving an element by the side it was entered is allowed in the search: it reaches nothing new, so it changes no result.

    add(build)
"""

import heapq
from collections import deque

import networkx as nx

PART = "@"          # space id + PART + part: R30@1 (stair ids start with #, so # can't be the separator)


def add(b):
    for t in b.types:
        h = usable(b, t, "ok")
        rt = round_trip(b, h)
        hc = usable(b, t, "okCertain")
        reach, back = rt
        trip = sorted(reach & back, key=flat_order)
        r = dict(reach=sorted(reach, key=flat_order), **{"return": sorted(back, key=flat_order)}, roundTrip=trip,
                 oneWay=sorted(reach - back, key=flat_order),
                 roundTripCertain=sorted(set.intersection(*round_trip(b, hc)), key=flat_order),
                 singlePointsOfFailure=single_points(b, h, set(trip)), depth=depth(b, h, trip),
                 metres=metres(b, t, trip), fewestFixes=fewest_fixes(b, t, set(trip)))
        b.results[t] = r


def flat_order(f):
    return int(f[1:]) if f[1:].isdigit() else 0


def base(x):
    return x.split(PART, 1)[0]


def usable(b, t, key):
    """The DiGraph of what type t can use (key: ok, or okCertain for the certain version), spaces split into parts."""
    g, h = b.g, nx.DiGraph()

    def node_ok(x):
        d = g.nodes[x]
        return d["layer"] == "element" and d["use"][t][key] or d["type"] == "space" and d["use"][t][key] \
            or d["type"] in ("site", "flat")

    def ends(z, arc):
        """The keys of zone z at this arc: the part it meets, or every part when z is split and the part is unknown."""
        parts = g.nodes[z].get("parts", {}).get(t, 1)
        if g.nodes[z]["type"] != "space" or parts <= 1:
            return [z]
        p = arc.get("part", {}).get(t)
        return [f"{z}{PART}{p}"] if p is not None else [f"{z}{PART}{q}" for q in range(parts)]

    for x in g.nodes:
        if node_ok(x):
            h.add_node(x)
    for u, v, a in g.edges(data=True):
        if not (node_ok(u) and node_ok(v)):
            continue
        if a["role"] == "approach":
            if a["use"][t][key]:
                h.add_edges_from((k, v) for k in ends(u, a))
        else:
            h.add_edges_from((u, k) for k in ends(v, a))
    return h


def search(h, start, flats, reverse=False):
    """Nodes reached from start (or that reach it, when reverse), never passing through a flat."""
    nxt = h.predecessors if reverse else h.successors
    seen, q = {start}, deque([start])
    while q:
        x = q.popleft()
        if x != start and x in flats:
            continue
        for y in nxt(x):
            if y not in seen:
                seen.add(y)
                q.append(y)
    return seen


def round_trip(b, h):
    """({flats reached}, {flats with a way back})."""
    flats = set(b.zones("flat"))
    if "site" not in h:
        return set(), set()
    return search(h, "site", flats) & flats, search(h, "site", flats, reverse=True) & flats


def single_points(b, h, trip):
    """{node: [flats]} for each element or space whose removal takes flats out of the round trip."""
    out = {}
    for x in sorted(b.elements() + b.zones("space")):
        keys = [k for k in h if base(k) == x]
        if not keys:
            continue
        reach, back = round_trip(b, h.subgraph(set(h) - set(keys)))
        lost = trip - (reach & back)
        if lost:
            out[x] = sorted(lost, key=flat_order)
    return out


def depth(b, h, trip):
    """{flat: [elements crossed there, back]} on the fewest-interactions route, never through another flat."""
    g, flats, out = b.g, set(b.zones("flat")), {}
    for f in trip:
        hf = h.subgraph(set(h) - (flats - {f}))
        there = nx.shortest_path(hf, "site", f)
        back = nx.shortest_path(hf, f, "site")
        out[f] = [sum(g.nodes[base(x)]["layer"] == "element" for x in p) for p in (there, back)]
    return out


def metres(b, t, trip):
    """{flat: metres} street to its nearest front door (step 4); a round-trip flat the navigation graph can't reach is
    reported navigationDisagrees."""
    g, out, missing = b.g, {}, []
    for f in trip:
        got = [b.metres[t][d] for d in g.nodes[f]["frontDoors"] if d in b.metres[t]]
        if got:
            out[f] = min(got)
        else:
            missing.append(f)
    if missing:
        b.report("navigationDisagrees", f"{t}: round trip in the access graph, but no usable way to the front door on the "
                                        f"navigation graph for {missing}")
    return out


def fewest_fixes(b, t, trip):
    """{flat: [node or arc id]} for each flat not in the round trip: the fewest failing nodes and arcs on a way there
    plus a way back (each found on its own). None for a flat with no way even with everything fixed: no element joins
    it to the street (a data gap, not a fix)."""
    g, flats = b.g, set(b.zones("flat"))

    def cost_in(u, v, a):
        """1 per failing thing crossed by moving u -> v: the arc (approach) and the node entered."""
        fails = []
        if a["role"] == "approach" and not a["use"][t]["ok"]:
            fails.append(f"{u}>{v}")
        d = g.nodes[v]
        if "use" in d and not d["use"][t]["ok"]:
            fails.append(v)
        return fails

    def cheapest(src, dst):
        best, heap = {src: (0, [])}, [(0, src, [])]
        while heap:
            c, x, path = heapq.heappop(heap)
            if x == dst:
                return path
            if c > best[x][0] or (x != src and x in flats):
                continue
            for y in g.successors(x):
                fails = cost_in(x, y, g.edges[x, y])
                nc = c + len(fails)
                if nc < best.get(y, (float("inf"),))[0]:
                    best[y] = (nc, path + fails)
                    heapq.heappush(heap, (nc, y, path + fails))
        return None

    out = {}
    for f in sorted(flats - trip, key=flat_order):
        there, back = cheapest("site", f), cheapest(f, "site")
        out[f] = None if there is None or back is None else sorted(set(there) | set(back))
    return out
