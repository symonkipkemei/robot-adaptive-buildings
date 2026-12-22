"""05's access graph read back: access-graph.v4.json as the graph 05's steps built, for 06, 07, the viewer and 01's
synthetic checks. They search it with 05's own functions (05_results: usable, search, round_trip), so no reader walks
the graph its own way.

    load(case) -> Build      g (the DiGraph), types, zones(), elements(), and results: the file's, per robot type
    fronts(b) -> [{flat, door}]                   every front door, in flat order
    usable(b, t, drop, force) -> DiGraph          what type t can use, with nodes taken out (drop: a door closed) or
                                                  failing nodes and approach arcs made usable (force: a fix), by id
    reached(b, h) -> {node}                       every node a route from the site gets to on h, never through a flat
    direct(b, door) -> [node]                     the fewest-steps way from the site to a front door, whatever a type
                                                  can use; [] when no element joins it to the street
    blocked(b, t, way) -> [(node or arc id, cause)]   what on that way type t can't use
    cause(use) -> str                             a use's cause in words: "P4 Fail", "climbsStairs"
"""

from importlib import import_module
from types import SimpleNamespace

import networkx as nx

from _lib_.graph import Build
from _lib_.inputs import GRAPH_FILE, OUTPUTS, read

results = import_module("05_results")


def load(case):
    """The case's access graph as a Build: its nodes and arcs on b.g, its results on b.results."""
    graph = read(OUTPUTS / case / GRAPH_FILE)
    b = Build(inputs=SimpleNamespace(case=case, robot_types=dict.fromkeys(graph["robotTypes"]), kg={}))
    b.g.add_nodes_from((n["id"], n) for n in graph["nodes"])
    b.g.add_edges_from((a["tail"], a["head"], a) for a in graph["arcs"])
    b.results = graph["results"]
    return b


def fronts(b):
    return [dict(flat=b.g.nodes[d]["flat"], door=d)
            for d in sorted((e for e in b.elements() if b.g.nodes[e]["type"] == "front"),
                            key=lambda d: (results.flat_order(b.g.nodes[d]["flat"]), d))]


def usable(b, t, drop=frozenset(), force=frozenset()):
    if force:
        g = b.g.copy()
        for x in force:
            d = g.edges[x.split(">", 1)] if ">" in x else g.nodes[x]
            d["use"] = {**d["use"], t: dict(d["use"][t], ok=True)}
        b = SimpleNamespace(g=g, types=b.types)
    h = results.usable(b, t, "ok")
    return h.subgraph(k for k in h if results.base(k) not in drop) if drop else h


def reached(b, h):
    return {results.base(k) for k in results.search(h, "site", set(b.zones("flat")))} if "site" in h else set()


def direct(b, door):
    flats = set(b.zones("flat"))
    try:
        return nx.shortest_path(b.g.subgraph(set(b.g) - flats), "site", door)
    except nx.NetworkXNoPath:
        return []


def blocked(b, t, way):
    g, out = b.g, []
    for u, v in zip(way, way[1:]):
        arc = g.edges[u, v]
        if arc["role"] == "approach" and not arc["use"][t]["ok"]:
            out.append((f"{u}>{v}", cause(arc["use"][t])))
        if "use" in g.nodes[v] and not g.nodes[v]["use"][t]["ok"]:
            out.append((v, cause(g.nodes[v]["use"][t])))
    return out


def cause(use):
    return "; ".join(f"{c['feature']} {c['verdict']}" if "feature" in c else c["capability"] for c in use["cause"])

