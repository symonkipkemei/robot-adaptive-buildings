"""04a's report: what the built graph offers, measured for the classes of 00. Never part of the graph.

Per level: nodes and links, the doors off the scope a class reaches, and a route report. A, the widest class, takes its
shortest route between the two reached doors farthest apart (no driving rule); each link of it has *room for two* if
the place it crosses fits A and B, the narrowest class, side by side (a disc w_A + w_B + 3 x 0.05 m wide fits there,
doorways shut), else it is *single file*. Run on the medial axis alone too: the figure is read from the building's
shape, so the two should agree. What two robots do when they meet is 06's. Also a plan per level.

    level_parts(lv, doors) -> {wide, shut, in_door}: the room-for-two area and the door-box points, for the report
    level_row(...), draw(...)
"""

import json
import math
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import networkx as nx  # noqa: E402
import numpy as np  # noqa: E402
import shapely  # noqa: E402
from matplotlib.collections import LineCollection  # noqa: E402
from shapely.geometry import Point  # noqa: E402
from shapely.ops import unary_union  # noqa: E402

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parents[1]))                   # pipeline/: pipeline_outputs
from pipeline_outputs import outputs  # noqa: E402
from importlib import import_module  # noqa: E402

door_box = import_module("02_scope").door_box                # step 2, imported by name (the file is numbered)

PASS_MARGIN = 0.15       # m beyond two widths for passing side by side (06's dynamics.py)
DOOR_REACH = 0.6         # m: a door counts as reached if a node a robot fits on is this close to its centre
DOOR_SHUT = 0.2          # m each side of a door's centre closed when finding room for two: covers walls up to 0.4 m

CLASSES = outputs("00-frameworks/robot") / "robot-classes.json"
ROBOT = json.load(open(CLASSES))
WIDTHS = {c["id"].split(".")[-1].upper(): c["width"] for c in ROBOT["classes"] if c["width"]}
MARGIN = ROBOT["margin"]                                    # m each side of a body (04d's body rule)
W_MIN, W_MAX = min(WIDTHS.values()), max(WIDTHS.values())
SINGLE_FILE = (W_MAX + W_MIN + PASS_MARGIN) / 2             # clearance under which two robots go single file (06)
FITS = W_MIN / 2 + MARGIN                                   # clearance the narrowest robot needs


def level_parts(lv, doors_here):
    """For the report only. Room for two: where a disc of radius SINGLE_FILE fits wholly inside the scope with every
    doorway shut (judged on the whole free floor, it bulged into a pair of doorways across a narrow corridor, or into
    the flat behind a door box; 2026-12-06). in_door: per node, whether it stands in a door box."""
    area = lv["scope"]
    shut = area.difference(unary_union([door_box(d, DOOR_SHUT) for d in doors_here])) if doors_here else area
    wide = shut.buffer(-SINGLE_FILE).buffer(SINGLE_FILE).intersection(area).buffer(0)
    doorway = unary_union([door_box(d) for d in doors_here]) if doors_here else None
    in_door = [bool(doorway is not None and doorway.covers(Point(n[0], n[1]))) for n in lv["nodes"]]
    return dict(wide=wide, shut=shut, in_door=in_door)


def graph_of(lv, need=0.0):
    """networkx graph of one level, keeping only links with at least `need` clearance."""
    G = nx.Graph()
    for a, b, length, kind, c in lv["links"]:
        if c >= need:
            G.add_edge(a, b, weight=length, kind=kind)
    return G


def door_nodes(lv, doors, G):
    """Per door: the graph node nearest its centre that is within DOOR_REACH, or None."""
    ids = [n for n in G.nodes]
    if not ids:
        return {d["id"]: None for d in doors}
    xy = np.array([lv["nodes"][n][:2] for n in ids])
    out = {}
    for d in doors:
        dist = np.hypot(xy[:, 0] - d["x"], xy[:, 1] - d["y"])
        k = int(dist.argmin())
        out[d["id"]] = ids[k] if dist[k] <= DOOR_REACH else None
    return out


def room_for_two(lv, wa, wb):
    """Where robots of widths wa and wb fit side by side: a disc (wa + wb) / 2 + PASS_MARGIN / 2 in radius (both bodies,
    a margin at each wall and one between) fits wholly inside the scope, doorways shut. For the widest and
    narrowest class this is lv["wide"]; other pairs are asked when they meet, so it is computed on demand."""
    r = (wa + wb + PASS_MARGIN) / 2
    if abs(r - SINGLE_FILE) < 1e-9:
        return lv["wide"]
    return lv["shut"].buffer(-r).buffer(r).intersection(lv["scope"]).buffer(0)


def route_report(lv, doors, wa, wb, kinds=("axis", "grid", "stitch")):
    """A's shortest route between the two reached doors farthest apart, and where on it B could pass beside A.

    No driving rule: A takes the shortest route it fits (free width >= wa + 2 x MARGIN). The graph measures; how two
    robots behave when they meet is 06's. Each link on the route is *room for two* if its middle lies where A and B fit
    side by side (room_for_two), else *single file*; consecutive single-file links make one stretch, tagged a doorway
    stretch if it touches a door box. kinds: the link kinds used (axis only, to compare: the figures should agree,
    since room for two is read from the geometry, not from the grid).

    Returns dict(doors, route, route_m, room_for_two: share of the route's length, single_file: [{m, doorway}]) or None.
    """
    N, D = lv["nodes"], lv["in_door"]
    G = nx.Graph()
    for a, b, length, kind, c in lv["links"]:
        if kind in kinds and c >= wa / 2 + MARGIN:
            G.add_edge(a, b, weight=length)
    at = {k: v for k, v in door_nodes(lv, doors, G).items() if v is not None}
    pairs = [(a, b) for a in at for b in at if a < b and nx.has_path(G, at[a], at[b])]
    if not pairs:
        return None
    da, db = max(pairs, key=lambda p: math.dist(N[at[p[0]]][:2], N[at[p[1]]][:2]))
    route = nx.shortest_path(G, at[da], at[db], weight="weight")
    seg = list(zip(route, route[1:]))
    if not seg:
        return None
    lens = np.array([math.dist(N[a][:2], N[b][:2]) for a, b in seg])
    mids = shapely.points([((N[a][0] + N[b][0]) / 2, (N[a][1] + N[b][1]) / 2) for a, b in seg])
    two = shapely.covers(room_for_two(lv, wa, wb), mids)
    stretches, cur = [], None
    for (a, b), l, ok in zip(seg, lens, two):
        if ok:
            cur = None
            continue
        if cur is None:
            cur = dict(m=0.0, doorway=False); stretches.append(cur)
        cur["m"] += float(l); cur["doorway"] |= bool(D[a] or D[b])
    total = float(lens.sum())
    return dict(doors=[da, db], route=route, two=[bool(x) for x in two], route_m=round(total, 1),
                room_for_two=round(float(lens[two].sum()) / total, 3) if total else 0.0,
                single_file=[dict(m=round(s["m"], 2), doorway=s["doorway"]) for s in stretches])


def level_row(lv, L, here, doors_here, build_s):
    """The report's row for one level: size, doors reached (per class too), the route report."""
    G = graph_of(lv, FITS)
    reached = door_nodes(lv, doors_here, G)
    comps = list(nx.connected_components(G))
    main = max(comps, key=len) if comps else set()
    test = route_report(lv, doors_here, W_MAX, W_MIN)
    axis_only = route_report(lv, doors_here, W_MAX, W_MIN, kinds=("axis",))
    kinds = {k: sum(1 for *_, kk, _ in lv["links"] if kk == k) for k in ("axis", "grid", "stitch")}
    row = dict(storey=here[0]["storey"], z=round(L["z"], 3), rooms=sorted(r["id"] for r in here), build_s=round(build_s, 1),
               floor_m2=round(lv["floor"].area, 1), scope_m2=round(lv["scope"].area, 1), wide_m2=round(lv["wide"].area, 1),
               nodes=len(lv["nodes"]), grid_nodes=sum(1 for n in lv["nodes"] if n[2] == "grid"), links=kinds,
               doors=len(doors_here),
               doors_reached=sum(v is not None for v in reached.values()),
               doors_on_main_piece=sum(v in main for v in reached.values() if v is not None), pieces=len(comps),
               unreached=[k for k, v in reached.items() if v is None],
               route=None if not test else {k: v for k, v in test.items() if k not in ("route", "two")},
               room_for_two_axis_only=None if not axis_only else axis_only["room_for_two"],
               per_class={c: dict(grid_points=sum(1 for n in lv["nodes"] if n[2] == "grid" and n[3] >= w / 2 + MARGIN),
                                  doors_reached=sum(v is not None for v in door_nodes(lv, doors_here, graph_of(lv, w / 2 + MARGIN)).values()))
                          for c, w in sorted(WIDTHS.items())},
               spaces=lv["sizes"])
    return row, test


def draw(lv, doors, test, title, path):
    fig, ax = plt.subplots(figsize=(9, 9))
    for p in shapely.get_parts(lv["floor"]):
        ax.fill(*p.exterior.xy, color="#f1f2f4", lw=0)
        for h in p.interiors:
            ax.fill(*h.xy, color="white", lw=0)
    for p in shapely.get_parts(lv["scope"]):
        ax.fill(*p.exterior.xy, color="#dde7f3", lw=0)
        for h in p.interiors:
            ax.fill(*h.xy, color="#f1f2f4", lw=0)
    for p in shapely.get_parts(lv["wide"]):
        if p.geom_type == "Polygon":
            ax.fill(*p.exterior.xy, color="#cfe8d8", lw=0)
    N = lv["nodes"]
    col = {"axis": ("#4a5560", 0.9), "grid": ("#2a9d5c", 0.35), "stitch": ("#d99a3a", 0.6)}
    for kind, (c, lw) in col.items():
        ax.add_collection(LineCollection([[N[a][:2], N[b][:2]] for a, b, _, k, _ in lv["links"] if k == kind], colors=c, lw=lw))
    for d in doors:
        ax.plot(d["x"], d["y"], "s", color="#222", ms=4)
    if test:                                               # the shortest route: green room for two, amber single file
        seg = list(zip(test["route"], test["route"][1:]))
        for ok, c in ((True, "#1f8a4c"), (False, "#e0a100")):
            ax.add_collection(LineCollection([[N[a][:2], N[b][:2]] for (a, b), t in zip(seg, test["two"]) if t == ok], colors=c, lw=2.6))
    handles = [plt.Line2D([], [], color=c, lw=2, label=k) for k, (c, _) in col.items()]
    handles += [plt.Line2D([], [], color="#1f8a4c", lw=2.6, label="route: room for two"), plt.Line2D([], [], color="#e0a100", lw=2.6, label="route: single file"),
                plt.Rectangle((0, 0), 1, 1, color="#dde7f3", label="scope"), plt.Rectangle((0, 0), 1, 1, color="#cfe8d8", label="room for two")]
    ax.legend(handles=handles, loc="lower center", ncol=4, frameon=False, bbox_to_anchor=(0.5, -0.08))
    ax.autoscale(); ax.set_aspect("equal"); ax.axis("off"); ax.set_title(title, fontsize=10)
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)
