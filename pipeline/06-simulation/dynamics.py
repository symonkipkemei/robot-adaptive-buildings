"""Step 06: dynamics. Robots delivering over time while the building changes and other agents get in the way (O3).

Runs the scenarios in scenarios.json on one building and judges each against its expected outcome:

    scenarios.json ──> for each scenario: robots, missions, events, people, information model, seed
                         │  fixed 0.1 s step; events change element state (door closed, stair closed, area slow)
                         │  each robot: plan -> look ahead -> wait / yield / pull over -> move; re-plan on news
                         ▼
                       results.json (per scenario: every robot's outcome and measures, the event log, the verdicts)
                       fleet.csv    (SC18: every seed's run)

The building is the three layers, joined by element id:
    navigation (04c, 04d) where a body moves: the hybrid graph (medial axis, each room's grid, the stitches between
                         them), links with clearance and rise, a door node at each door
    knowledge graph (03) what each element is (v5): doors (front doors, entrances), stairs, spaces, storeys
    classes (00)         body, speed, step and riser limits, door access (open only, manual, API), lift access

Planning is on the hybrid graph, axis, grid and stitch links alike, filtered per class by 04d's class network (clearance
at least half the width plus the margin, steps within the step limit, stairs within the riser limit if the class
climbs), then by the state the robot knows:
a locked door is closed to everyone; a closed door to "open only" classes (manual and API classes open it, taking
OPEN_DOOR_S); a closed stair to everyone; an obstacle narrows the links beside it.

Other agents aren't in the graph. A robot looks LOOK_GAP m past its body along its path: an agent there that its body
can't pass side by side (twice the link's clearance under the two widths plus PASS_MARGIN) makes it wait. Two robots
waiting for each other for DEADLOCK_S: one pulls over to the nearest point wide enough for both, behind it, and waits
for the other to pass; with no such point one goes through and the overlap is counted, never hidden (O3 §3).
People: the robot slows within slow_within of one, waits if it can't pass, and gives way in a standoff.
Passing side by side is a way round on the graph (go_round): the one passing plans past the other over the nodes
beside it, so both stay on the graph; with no way round it waits.

Lifts (O3 B5, B6), added here because 07-12 have no lift links: the doors named as lift doors, stacked on storeys, are
one lift's stops. Only classes with lift access (C2 API, C3 buttons) may call it. The car runs first come first served,
at the scenario's speed, door time and capacity; a robot calls it at the door, waits, boards, rides, and gets out.

Not modelled (O3 §2.4): turning on the spot, headings, battery. A robot's body is a disc of its width for passing and its depth for following.

Reads 04c's graphs/building.json, 04d's class-network.json, 03's knowledge-graph.v5.json, 05's access-graph.v4.json, 02a's elements.json, 00's robot-classes.json, and for the
synthetic building the element names in 01's expected.json. Writes outputs/<case>/results.json and fleet.csv.

    python dynamics.py                      # every scenario on the synthetic building
    python dynamics.py SC03 SC04            # some scenarios
"""

import csv
import heapq
import json
import math
import random
import re
import sys
import time
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # pipeline/: pipeline_outputs
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "05-access-graph"))
from pipeline_outputs import outputs  # noqa: E402
from frameworks import ROBOT_CLASSES, network  # noqa: E402
from _lib_ import read as access  # noqa: E402
from _lib_.inputs import GRAPH_FILE, bare  # noqa: E402
from _lib_.inputs import OUTPUTS as ACCESS  # noqa: E402
from scipy.spatial import cKDTree  # noqa: E402

HERE = Path(__file__).parent
SCENARIOS = HERE / "scenarios.json"
NAVIGATION = outputs("04-navigation-graph/04c-connect")
NETWORK = outputs("04-navigation-graph/04d-classify")
KG = outputs("03-knowledge-graph")
KG_FILE = "knowledge-graph.v5.json"
ELEMENTS = outputs("02-building-analysis/02a-element-classification")
CLASSES = ROBOT_CLASSES
SYNTHETIC = outputs("01-building-data/ifc")
OUTPUTS = outputs("06-simulation")

STAIR_SPEED = 0.4        # share of a climber's speed on a flight (BIM2Bot Lab's stairSpeedFactor for legged robots)
OPEN_DOOR_S = 4.0        # s for a manual or API class to open a closed door and pass (no model holds D7)
PASS_MARGIN = 0.15       # m beyond the two widths for passing side by side: the margin each side, and between
LOOK_GAP = 0.3           # m kept clear in front of a body; also how far a follower stays behind
NEAR_MISS_GAP = 0.2      # m: passing a person with less spare width than this is a near miss
REFUGE_REACH = 15.0      # m: how far back a robot looks for a point wide enough to pull over
PEOPLE_SLOW = 0.35       # share of speed within slow_within of a person (BIM2Bot Lab's slowFactor)
RESERVE_WAIT = 60.0      # s waiting for a single-file stretch before going in anyway (the deadlock rule then decides)
STUCK_S = 18.0           # s blocked by the same agent before it counts as a standoff, mutual or not
REFUGE_WAIT = 15.0       # s a robot waits where it pulled over before it goes on anyway
REFUGE_TRIES = 12        # refuge points tried, nearest first, before giving up on pulling over (each a plan)
LIFT_PLAN_SPEED = 1.0    # m/s: the car's speed for planning (the run uses the scenario's)
LIFT_PLAN_DOOR_S = 3.0   # s: a door cycle, for planning
# O3 §4: a robot's outcome. PASS, or FAIL with the first of these modes it hits, checked in this order; each scenario
# says beforehand which outcome it expects for each robot. Thresholds are the scenario's "success" block, else the network framework's.
FAIL_MODES = ["NO_ROUTE", "NO_TURN", "TIMEOUT", "COLLISION", "NEAR_MISS", "LATE", "WASTED", "STUCK"]
# Turning (O2 P2): a robot turns round only where twice the clearance takes its turning circle plus a margin each side
# (turning_diameter + 2 x margin, 02d's P2 need: C5 0.99 + 0.10 = 1.09 m). It can reverse at most its body length plus
# REVERSE_EXTRA to reach such a place. A new path that sets off more than REVERSE_ANGLE from the robot's heading is a
# turn round. Before this (2026-11-28) robots were discs that spun anywhere: C5 drove into the 1.0 m dead-end store and out
# again, where 02d says it can't turn.
REVERSE_EXTRA = 0.5      # m reversed beyond the body's own length
REVERSE_ANGLE = 120.0    # degrees between heading and the new path's first 0.4 m that make it a turn round
TRACE_STEP = 0.5         # s between recorded positions (the viewer interpolates between them)
KERB = 1.0               # m beyond an entrance's street point, where a robot backing out waits (Building._kerbs)
ROUND_AHEAD = 4.0       # m past the other that the line they pass on runs (go_round)
ROUND_BEHIND = 2.0       # m behind a that it runs
ROUND_EXTRA = 4.0        # m a way round may add to the path before the body waits instead
ROUND_RETRY = 0.5        # s between tries round the same body
DELAY_TOLERANCE = 0.5    # s: a run this close to its undisturbed time counts as not delayed (0.1 s steps)


# ---------------------------------------------------------------- building

class Building:
    """The navigation graph with its doors, stairs, rooms and entrances, and the names a scenario uses for them."""

    def __init__(self, case):
        g = load(NAVIGATION / case / "graphs" / "building.json")
        net = load(NETWORK / case / "class-network.json")
        nf, ef = g["node_fields"], g["edge_fields"]
        self.xyz = [(n[nf.index("x")], n[nf.index("y")], n[nf.index("z")]) for n in g["nodes"]]
        self.room = [n[nf.index("room")] for n in g["nodes"]]
        self.node_kind = [n[nf.index("kind")] for n in g["nodes"]]
        i = {f: k for k, f in enumerate(ef)}
        self.edges = [dict(a=e[0], b=e[1], length=e[i["length"]], kind=e[i["kind"]], clearance=e[i["clearance"]],
                           rise=e[i["rise"]], door=e[i["door"]], lift=e[i["lift"]]) for e in g["edges"]]
        self.building_links = g["medial_edges"]
        self.adj = defaultdict(list)
        for k, e in enumerate(self.edges):
            self.adj[e["a"]].append((e["b"], k))
            self.adj[e["b"]].append((e["a"], k))
        self._widths()
        self.door_node = {d: v["node"] for d, v in g["door_nodes"].items()}
        self.node_door = {n: d for d, n in self.door_node.items()}
        self.kg = load(KG / case / KG_FILE)
        self.storeys = sorted((dict(name=n["name"], z=n["floorLevel"]) for n in self.kg["nodes"] if n["type"] == "bot:Storey"),
                              key=lambda s: s["z"])
        self.margin = load(CLASSES)["margin"]
        self.classes = {c["id"].split(".")[1].upper(): c for c in load(CLASSES)["classes"] if c["id"] != "probe"}
        self.network, self.causes, self.doorstep = net["network"], net["causes"], net["doorstep"]
        self.directed = {c: {int(k): w for k, w in ways.items()} for c, ways in net.get("directed", {}).items()}
        self._names(case)
        self.stair_of = {int(k): self.names.get(ref, ref) for k, ref in net["stair_of"].items()}
        self.approach, self.entrances = g["approach"], g["entrances"]
        self._stretches()
        self.lifts = g["lifts"]
        self._access(case, net)
        self._kerbs()

    def _access(self, case, net):
        """access_block[class]: {(link, node it is crossed from): (element, cause)}, the node None for a link the class
        can't cross either way. 05's own verdicts (access-graph.v4.json) laid on the navigation graph, not checked
        again here, so 06 never plans a crossing that 05 closes for that class in that direction (user, 2026-12-18:
        if access can't pass, the simulation fails).

        An element the class can't use closes every link of it. An approach arc z>E that fails closes E's links only
        where they are entered from space z: one-sided. On Building A C4 can go through D1013 from R186 but not from
        R184 (D2, 0.85 m against 0.87 m). Until now 06 ignored the direction and drove back that way, so it delivered
        25 times alone against 05's 21 round trips.

        The links of an element are the ones 05 takes as its witness (05/04_navigation.py): a door's or front
        door's tagged links, a stair's links (04d's stair_of), a lift's links, and an opening's links between two of its
        stops in different rooms. A door also owns its doorway: the nodes with no room next to its tagged links, and
        those joined to them (each to the nearest door), and every link touching them. Its tagged links alone left a
        way round: on Building A C4 went from R184's grid onto a roomless grid node in D1013's doorway and stitched
        into the door's links past the R184 end, where the one-sided check sat. A link enters E from z when it leaves
        a node of space z (the street is the site) that isn't part of E for a node of E or of another space."""
        self.access_block = {}
        path = ACCESS / case / GRAPH_FILE
        if not path.exists():
            return
        g = load(path)
        by_id = {n["id"]: n for n in g["nodes"]}
        links = defaultdict(set)
        roomless = lambda n: self.room[n] is None and self.node_kind[n] not in ("street", "tread", "landing")
        doorway, queue = {}, []                              # roomless node -> the door whose doorway it is
        for k, e in enumerate(self.edges):
            if e["door"]:
                links[e["door"]].add(k)
                for n in (e["a"], e["b"]):
                    if roomless(n) and n not in doorway:
                        doorway[n] = e["door"]
                        queue.append(n)
            if e["kind"] == "lift":
                links[self.lifts[e["lift"]]["name"]].add(k)
        for n in queue:                                      # breadth first: each roomless node to the nearest door
            for m, _ in self.adj[n]:
                if m not in doorway and roomless(m):
                    doorway[m] = doorway[n]
                    queue.append(m)
        for n, d in doorway.items():
            links[d].update(k for _, k in self.adj[n])
        for k, ref in net["stair_of"].items():
            links[ref].add(int(k))
        for n in g["nodes"]:
            if n["type"] == "opening":
                stops = set(n.get("stops", []))
                links[n["id"]] = {k for s in stops for m, k in self.adj[s] if m in stops and self.room[m] != self.room[s]}

        def space(n):
            return "site" if self.node_kind[n] == "street" else self.room[n]

        def inside(e, n):
            kind = by_id[e]["type"]
            if kind in ("door", "front"):
                return doorway.get(n) == e or self.door_node.get(e) == n
            return kind == "stair" and self.node_kind[n] in ("tread", "landing")

        def entries(e, k):
            """[(node the link is entered from, its space)]: the ways link k enters element e from a space."""
            a, c = self.edges[k]["a"], self.edges[k]["b"]
            return [(u, space(u)) for u, v in ((a, c), (c, a))
                    if space(u) is not None and not inside(e, u) and (inside(e, v) or space(v) != space(u))]

        failing = defaultdict(list)                         # element -> [(space, arc)] approach arcs that fail somewhere
        for a in g["arcs"]:
            if a["role"] == "approach":
                failing[a["head"]].append((a["tail"], a))
        for t in g["robotTypes"]:
            blk = {}
            for e, ks in links.items():
                node = by_id.get(e)
                if node is None or node["layer"] != "element":
                    continue
                if not node["use"][t]["ok"]:
                    why = f"{self.label(e)}: {access.cause(node['use'][t])} (access graph)"
                    blk.update({(k, None): (e, why) for k in ks})
                    continue
                closed = {z: a for z, a in failing[e] if not a["use"][t]["ok"]}
                for k in ks if closed else ():
                    for u, z in entries(e, k):
                        if z in closed:
                            blk[(k, u)] = (e, f"{self.label(e)} entered from {self.label(z)}: "
                                              f"{access.cause(closed[z]['use'][t])} (access graph)")
            self.access_block[t] = blk

    def _kerbs(self):
        """kerb[street node]: a node KERB m further out from each entrance's street point, on a street link: where a
        robot backing out of the building waits, clear of the doorway. The street point is the graph's only outdoor
        node, and the one whoever leaves walks out to: a robot that backed onto it stood in the way of the person it
        backed out for (Building A, C5 to F10, 2026-12-07)."""
        self.kerb = {}
        for a in set(self.approach.values()):
            near = [self.xyz[m] for m, _ in self.adj[a]]
            if not near:
                continue
            x, y, z = self.xyz[a]
            dx, dy = x - sum(p[0] for p in near) / len(near), y - sum(p[1] for p in near) / len(near)
            h = math.hypot(dx, dy)
            if h < 1e-6:
                continue
            n = len(self.xyz)
            self.xyz.append((x + KERB * dx / h, y + KERB * dy / h, z))
            self.room.append(None)
            self.node_kind.append("street")
            self.node_clear[n] = KERB
            k = len(self.edges)
            self.edges.append(dict(a=a, b=n, length=KERB, kind="street", clearance=KERB, width=KERB, rise=0.0, door=None, lift=None))
            self.adj[a].append((n, k))
            self.adj[n].append((a, k))
            self.kerb[a] = n
        self._tree = cKDTree([(x, y, z * 10) for x, y, z in self.xyz])

    def _names(self, case):
        """name -> id for doors, rooms and stairs: the synthetic building's names, or the ids themselves elsewhere."""
        exp = SYNTHETIC / case / "expected.json"
        ids = load(exp)["ids"] if exp.exists() else dict(doors={}, rooms={}, stairs={})
        self.doors = dict(ids["doors"])
        self.rooms = dict(ids["rooms"])
        self.stair_keys = {k: v["stair"] for k, v in ids["stairs"].items()}
        # Names first, from the building's own list: the bare-id entries added next mustn't overwrite them
        # (they did, and "stairs:core A/*" then matched no link).
        # Each list on its own: a door and a room can share a name ("Level 1/core B"), and merging the lists lost the door.
        self.names = {}
        for names in (self.rooms, self.stair_keys, self.doors):
            self.names.update({v: k for k, v in names.items()})
        for n in self.kg["nodes"]:                      # bare ids always work too
            ref = bare(n["id"])
            if n["type"] == "elt:Door":
                self.doors.setdefault(ref, ref)
            elif n["type"] == "bot:Space":
                self.rooms.setdefault(ref, ref)
            elif n["type"] == "elt:Stair":
                self.stair_keys.setdefault(ref, ref)
        for v in list(self.doors.values()) + list(self.rooms.values()) + list(self.stair_keys.values()):
            self.names.setdefault(v, v)

    def _widths(self):
        """node_clear[n]: half the free width of the space at node n; each link's width: the same for the link.

        On the medial axis both are the link's clearance. A grid link's clearance is its distance to the walls, not the
        space's free width (41,732 of Building A's 47,200 grid links were under the single-file half-width), so a grid
        node takes the width of the axis node it is stitched to, else of the nearest axis node in its room."""
        self.node_clear = defaultdict(float)
        for e in self.edges[:self.building_links]:
            if e["kind"] not in ("grid", "stitch"):
                for n in (e["a"], e["b"]):
                    self.node_clear[n] = max(self.node_clear[n], e["clearance"])
        for e in self.edges:
            if e["kind"] == "stitch":
                self.node_clear[e["a"]] = self.node_clear[e["b"]]
        axis, loose = defaultdict(list), defaultdict(list)
        for n, kind in enumerate(self.node_kind):
            if kind == "floor" and self.room[n] is not None:
                axis[self.room[n]].append(n)
            elif kind == "grid" and n not in self.node_clear:
                loose[self.room[n]].append(n)
        for r, nodes in loose.items():
            if axis[r]:
                _, nearest = cKDTree([self.xyz[n][:2] for n in axis[r]]).query([self.xyz[n][:2] for n in nodes])
                for n, i in zip(nodes, nearest):
                    self.node_clear[n] = self.node_clear[axis[r][i]]
        for e in self.edges:
            e["width"] = min(self.node_clear[e["a"]], self.node_clear[e["b"]]) if e["kind"] in ("grid", "stitch") \
                else e["clearance"]
        self._tree = cKDTree([(x, y, z * 10) for x, y, z in self.xyz])     # heights stretched: one storey at a time

    def nodes_near(self, p, r):
        """The nodes within r m of p in plan, on p's storey."""
        return self._tree.query_ball_point((p[0], p[1], p[2] * 10), r)

    def _stretches(self):
        """stretch_of[edge] = an id shared by each run of links too narrow for two robots side by side (O3 §3).

        Single file where twice the clearance is under the widest and narrowest class side by side plus PASS_MARGIN
        (0.57 + 0.41 + 0.15 = 1.13 m): a doorway, the pinch, the store, the vestibule. Stair flights are left out (1.8 m).
        """
        ws = [c["width"] for c in self.classes.values()]
        self.single_file = (max(ws) + min(ws) + PASS_MARGIN) / 2
        narrow = [k for k, e in enumerate(self.edges) if e["kind"] != "stair" and e["width"] < self.single_file]
        parent = {}

        def find(x):
            while parent.setdefault(x, x) != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x
        for k in narrow:
            e = self.edges[k]
            parent[find(("n", e["a"]))] = find(("n", e["b"]))
        self.stretch_of = {k: find(("n", self.edges[k]["a"])) for k in narrow}

    def add_lift(self, name, stops, x, y):
        """A lift between these stop nodes: a link of kind "lift" between every two of its stops. Returns its index."""
        idx = len(self.lifts)
        self.lifts.append(dict(name=name, x=x, y=y, stops=list(stops), zs=[self.xyz[n][2] for n in stops]))
        for i, a in enumerate(stops):
            for b in stops[i + 1:]:
                k = len(self.edges)
                dz = abs(self.xyz[b][2] - self.xyz[a][2])
                self.edges.append(dict(a=a, b=b, length=dz, kind="lift", clearance=9.0, width=9.0, rise=dz, door=None, lift=idx))
                self.adj[a].append((b, k))
                self.adj[b].append((a, k))
        return idx

    def remove_lifts_after(self, n_lifts, n_edges):
        """Undo add_lift calls made after there were n_lifts lifts and n_edges links (a what-if lift is per scenario)."""
        for n in list(self.adj):
            self.adj[n] = [(m, k) for m, k in self.adj[n] if k < n_edges]
        del self.edges[n_edges:]
        del self.lifts[n_lifts:]

    # -- names
    def door_id(self, name):
        if name not in self.doors:
            raise ValueError(f"no door named {name!r}")
        return self.doors[name]

    def room_nodes(self, name):
        rid = self.rooms.get(name, name)
        nodes = [n for n, r in enumerate(self.room) if r == rid]
        if not nodes:
            raise ValueError(f"room {name!r} ({rid}) has no medial point: not walkable in the model")
        return rid, nodes

    def place(self, spec):
        """The node a scenario names: a door ('Level 1/x'), 'room:<name>' (its middle), or '<room>@x=<v>'."""
        if spec.startswith("room:"):
            rid, nodes = self.room_nodes(spec[5:])
            room = next(n for n in self.kg["nodes"] if n["id"] == f"space/{rid}")
            cx, cy = room["x"], room["y"]
            return min(nodes, key=lambda n: math.hypot(self.xyz[n][0] - cx, self.xyz[n][1] - cy))
        if "@x=" in spec:
            name, x = spec.split("@x=")
            _, nodes = self.room_nodes(name)
            ys = sorted(self.xyz[n][1] for n in nodes)
            ymid = ys[len(ys) // 2]
            return min(nodes, key=lambda n: abs(self.xyz[n][0] - float(x)) + 0.2 * abs(self.xyz[n][1] - ymid))
        if spec in self.rooms and spec not in self.doors:
            return self.place("room:" + spec)
        d = self.door_id(spec)
        if d not in self.door_node:
            raise ValueError(f"door {spec!r} ({d}) has no door node: no medial link passes it")
        return self.door_node[d]

    def label(self, ref):
        return self.names.get(ref, ref)


# ---------------------------------------------------------------- state and planning

class State:
    """What is closed, locked, slow or in the way, as a set of facts that can be copied (what one robot knows)."""

    def __init__(self):
        self.closed_doors, self.locked_doors, self.closed_stairs, self.lifts_down = set(), set(), set(), set()
        self.slow = {}               # room id -> speed factor
        self.narrowed = {}           # edge -> clearance left beside an obstacle
        self.cart_gap = {}           # edge -> metres between the link and the nearest obstacle box (links near one)

    def copy(self):
        s = State()
        s.closed_doors, s.locked_doors, s.closed_stairs = set(self.closed_doors), set(self.locked_doors), set(self.closed_stairs)
        s.lifts_down = set(self.lifts_down)
        s.slow, s.narrowed, s.cart_gap = dict(self.slow), dict(self.narrowed), dict(self.cart_gap)
        return s

    def facts(self):
        return ({("door closed", d) for d in self.closed_doors} | {("door locked", d) for d in self.locked_doors}
                | {("stair closed", s) for s in self.closed_stairs} | {("lift out of service", f) for f in self.lifts_down})


DETOUR_EASE = 0.5   # m: a body moves over into a cart's gap over this stretch before it, and back after
CART_REACH = 1.0   # m: links nearer an obstacle box than this have their distance noted; wider than any class's half-width


def segment_box_gap(a, c, box):
    """Metres between the segment a-c and the box [x0, y0, x1, y1] in plan: 0 when the segment touches or crosses it."""
    x0, y0, x1, y1 = box
    (ax, ay), (cx, cy) = a, c
    t0, t1, dx, dy = 0.0, 1.0, cx - ax, cy - ay        # Liang-Barsky: does the segment enter the box?
    for p, q in ((-dx, ax - x0), (dx, x1 - ax), (-dy, ay - y0), (dy, y1 - ay)):
        if p == 0:
            if q < 0:
                break
        elif p < 0:
            t0 = max(t0, q / p)
        else:
            t1 = min(t1, q / p)
    else:
        if t0 <= t1:
            return 0.0
    def to_box(x, y):
        return math.hypot(max(x0 - x, 0.0, x - x1), max(y0 - y, 0.0, y - y1))
    def to_seg(x, y):
        L2 = dx * dx + dy * dy
        u = 0.0 if L2 == 0 else max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / L2))
        return math.hypot(ax + u * dx - x, ay + u * dy - y)
    return min(to_box(ax, ay), to_box(cx, cy), *(to_seg(x, y) for x, y in ((x0, y0), (x0, y1), (x1, y0), (x1, y1))))


def static_block(b, k, cls, goal_doors=frozenset(), frm=None):
    """Why the class can never use link k, crossed from node frm, or None: the class network's cause (04d), its
    directed cause for that way when the way matters; frm None takes the cause either way. A front door the robot is
    delivering to, or setting off from, has its own failures lifted, passage and doorstep alike (it stops there, it
    doesn't go through: user, 2026-11-29). Then 05's access graph, per way across (Building._access).
    A body that isn't a class (a person, the probe) and a what-if lift take the body rule."""
    cid = cls.get("id", "").split(".")[-1].upper()
    row = None if cls.get("probe") else b.network.get(cid)
    if row is None or k >= len(row):
        return body_rule(b, k, cls)
    ways = b.directed.get(cid, {}).get(k)
    i = ways[0 if frm == b.edges[k]["a"] else 1] if ways and frm is not None else row[k]
    if i >= 0:
        c = b.causes[i]
        if not (c["kind"] == "passage" and c["element"] in goal_doors):
            return c["text"]
    # Then 05's verdict on the element the link crosses, for this way across (Building._access). A front door the
    # robot delivers to or sets off from is 05's to judge as a whole: deliveries.py sends a robot only to a front door
    # on 05's round trip.
    blk = b.access_block.get(cid)
    hit = blk and (blk.get((k, None)) or (blk.get((k, frm)) if frm is not None else None))
    return hit[1] if hit and hit[0] not in goal_doors else None


def body_rule(b, k, cls):
    """Why a body (a person, the probe) can't use link k: its width, step or riser limit, or lift access."""
    e = b.edges[k]
    if e["kind"] == "lift":
        return None if cls.get("lift_access") in ("api", "buttons") else "can't call a lift (no lift access)"
    need = cls["width"] / 2 + b.margin
    if e["clearance"] < need - 1e-9:
        return f"passage {2 * e['clearance']:.2f} m < {2 * need:.2f} m"
    if e["kind"] == "stair":
        if not cls["climbs_stairs"]:
            return "doesn't climb stairs"
        if e["rise"] > cls["max_riser"] + 1e-3:
            return f"riser {e['rise']:.3f} m > {cls['max_riser']:.3f} m ({b.stair_of.get(k, 'stair')})"
    if e["kind"] == "step" and e["rise"] > cls["max_step"] + 1e-3:
        return f"step {e['rise']:.2f} m > {cls['max_step']:.2f} m"
    return None


def dynamic_block(b, k, cls, state):
    """(element blocking link k now, extra seconds to pass) under this state, for this class."""
    e = b.edges[k]
    if e["kind"] == "lift":
        name = b.lifts[e["lift"]]["name"]
        return (("lift out of service", name), 0.0) if name in state.lifts_down else (None, 0.0)
    d = e["door"]
    if d and d in state.locked_doors:
        return ("door locked", d), 0.0
    extra = 0.0
    if d and d in state.closed_doors:
        if cls["door_access"] in ("manual", "api"):
            extra = OPEN_DOOR_S / 2                    # each door node has a link on each side
        else:
            return ("door closed", d), 0.0
    st = b.stair_of.get(k)
    if st and st in state.closed_stairs:
        return ("stair closed", st), 0.0
    # A grid or stitch link through the cart, or passing closer than the class's half-width and margin, is shut: the
    # robot goes round it on the grid beside it, or waits if none is left (student, 2026-12-18: it drove through the
    # carts). An axis link through it is the passage's centre line: there the gap test below, on the real free width
    # beside the cart, says whether the class passes, and the body moves over into the gap (Agent.pos).
    if e["kind"] != "floor" and k in state.cart_gap and state.cart_gap[k] < cls["width"] / 2 + b.margin - 1e-9:
        return ("obstacle", "a cart in the way"), 0.0
    if k in state.narrowed and state.narrowed[k] < cls["width"] / 2 + b.margin - 1e-9:
        return ("obstacle", f"{2 * state.narrowed[k]:.2f} m left"), 0.0
    return None, extra


def edge_time(b, k, cls, state):
    e = b.edges[k]
    if e["kind"] == "lift":                           # planning estimate: one door cycle to board, the ride, one to leave
        return e["rise"] / LIFT_PLAN_SPEED + 3 * LIFT_PLAN_DOOR_S
    v = cls["speed"] * (STAIR_SPEED if e["kind"] == "stair" else 1.0)
    rooms = {b.room[e["a"]], b.room[e["b"]]}
    f = min([state.slow[r] for r in rooms if r in state.slow] or [1.0])
    return e["length"] / (v * f)


def plan(b, cls, state, sources, targets, avoid=frozenset(), static=True):
    """(path of nodes, seconds) by Dijkstra from any source to any target, or (None, None). avoid: nodes not to enter."""
    targets = set(targets)
    goal_doors = frozenset(b.node_door[n] for n in (*targets, *sources) if n in b.node_door)
    dist = {s: 0.0 for s in sources}
    prev = {}
    heap = [(0.0, s) for s in sources]
    heapq.heapify(heap)
    while heap:
        t, n = heapq.heappop(heap)
        if t > dist.get(n, math.inf):
            continue
        if n in targets:
            path = [n]
            while path[-1] in prev:
                path.append(prev[path[-1]])
            return path[::-1], t
        for m, k in b.adj[n]:
            if m in avoid:
                continue
            if static and static_block(b, k, cls, goal_doors, n):
                continue
            blocked, extra = dynamic_block(b, k, cls, state)
            if blocked:
                continue
            nt = t + edge_time(b, k, cls, state) + extra
            if nt < dist.get(m, math.inf):
                dist[m], prev[m] = nt, n
                heapq.heappush(heap, (nt, m))
    return None, None


def why_not(b, cls, state, sources, targets):
    """The reason a class has no route now: the closed elements on its usual way, and what stops the other ways."""
    probe = dict(cls, width=0.0, climbs_stairs=True, max_riser=9.0, max_step=9.0, door_access="open_only", lift_access="buttons",
                 probe=True)
    usual, _ = plan(b, cls, State(), sources, targets)
    closed = []
    if usual:
        for a, c in zip(usual, usual[1:]):
            k = next(k for m, k in b.adj[a] if m == c)
            blk, _ = dynamic_block(b, k, cls, state)
            if blk and blk not in closed:
                closed.append(blk)
    other, _ = plan(b, probe, state, sources, targets)          # any way at all, given what is closed
    stop = None
    if other:
        for a, c in zip(other, other[1:]):
            k = next(k for m, k in b.adj[a] if m == c)
            stop = static_block(b, k, cls, frm=a)
            if stop:
                break
    parts = [f"{kind} {b.label(ref)}" for kind, ref in closed] or (["no route even with nothing closed"] if not usual else [])
    # With something closed in the way and no class limit on the way round it, the way round goes through it too.
    parts.append(f"other way: {stop}" if stop else "no way around it")
    return "; ".join(parts)


# ---------------------------------------------------------------- agents

class Agent:
    """A robot or a person moving along a path of medial nodes."""

    def __init__(self, name, cls, b, node, person=False):
        self.name, self.cls, self.b, self.person = name, cls, b, person
        self.width = cls["width"]
        self.depth = cls.get("depth", cls["width"])
        self.node, self.path, self.i, self.s = node, [node], 0, 0.0
        self.state = "idle"                       # idle, moving, waiting, refuge, dwelling, done, failed
        self.goals, self.goal = [], None
        self.known = None                         # State this robot plans with (None: the fleet's, i.e. the true one)
        self.stats = defaultdict(float)
        self.stats["replans"] = 0
        self.waiting_for, self.wait_run, self.wait_where = None, 0.0, defaultdict(float)
        self.retry_at, self.dwell_until, self.reason, self.arrived, self.travelled_nodes = 0.0, 0.0, None, [], [node]
        self.refuge_from, self.ghost = None, {}
        self.yield_run = 0.0
        self.round_at = {}                        # other's name -> when it last tried a way round them (go_round)
        self.rounding = {}                        # other's name -> until when it is passing them on its own side

    # position
    def pos(self):
        if getattr(self, "in_lift", None) is not None:
            car = self.in_lift
            return (car["x"], car["y"], car["z"])
        if self.i >= len(self.path) - 1:
            return self.b.xyz[self.path[-1]]
        a, c = self.b.xyz[self.path[self.i]], self.b.xyz[self.path[self.i + 1]]
        L = math.dist(a, c) or 1.0
        t = min(self.s / L, 1.0)
        p = tuple(a[j] + t * (c[j] - a[j]) for j in range(3))
        k = self.edge_now() if getattr(self, "detour", None) else None
        if k is None or self.b.edges[k]["kind"] != "floor":
            return p
        # On the axis by a cart: moved over to the middle of the gap beside it from DETOUR_EASE before the cart to as far
        # after it (a body's half-length clears its ends), eased in and out over as much again, whatever axis link it is on.
        for cx, cy, cz, ux, uy, ox, oy, half, _ in self.detour.values():
            along, lat = (p[0] - cx) * ux + (p[1] - cy) * uy, (p[0] - cx) * -uy + (p[1] - cy) * ux
            if abs(p[2] - cz) < 1.0 and abs(lat) < 1.0 and abs(along) < half + 2 * DETOUR_EASE:
                f = min(1.0, (half + 2 * DETOUR_EASE - abs(along)) / DETOUR_EASE)   # all the way over from half a metre out
                return (p[0] + f * ox, p[1] + f * oy, p[2])
        return p

    def edge_now(self):
        if self.i >= len(self.path) - 1:
            return None
        a, c = self.path[self.i], self.path[self.i + 1]
        return next((k for m, k in self.b.adj[a] if m == c), None)

    def ahead(self, reach):
        """[(along, point a, point b, edge)] for the path segments within reach ahead of the body's centre."""
        out, along = [], -self.s
        for j in range(self.i, len(self.path) - 1):
            a, c = self.path[j], self.path[j + 1]
            pa, pc = self.b.xyz[a], self.b.xyz[c]
            k = next((k for m, k in self.b.adj[a] if m == c), None)
            out.append((along, pa, pc, k))
            along += math.dist(pa, pc)
            if along > reach:
                break
        return out


def seg_point(p, a, c):
    """(distance from p to segment a-c in plan, position along it) with heights ignored."""
    ax, ay, cx, cy, px, py = a[0], a[1], c[0], c[1], p[0], p[1]
    dx, dy = cx - ax, cy - ay
    L2 = dx * dx + dy * dy
    t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L2))
    return math.hypot(ax + t * dx - px, ay + t * dy - py), t * math.sqrt(L2)


# ---------------------------------------------------------------- simulation

class Sim:
    """One run of one scenario."""

    def __init__(self, b, sc, defaults, seed=None):
        # A scenario overrides a default of the same name, except "people": there it lists the people, not their settings.
        self.b, self.sc, self.d = b, sc, {**defaults, **{k: v for k, v in sc.items() if k in defaults and k != "people"}}
        self.t, self.dt = 0.0, self.d["step"]
        self.rng = random.Random(seed if seed is not None else self.d["seed"])
        self.truth = State()
        self.detour, self.cart_boxes = {}, {}   # axis link -> the body's way through a cart's gap; the boxes on it
        self.robots, self.people, self.log = [], [], []
        self.events = sorted(sc.get("events", []), key=lambda e: e["t"])
        self.holders = defaultdict(dict)              # stretch -> {agent: the node it entered by (None: was inside)}
        self.frames, self.next_frame = [], 0.0
        lift = {**self.d.get("lift", {}), **sc.get("lift", {})}
        self.cars = [dict(name=L["name"], x=L["x"], y=L["y"], stops=L["stops"], zs=L["zs"], z=L["zs"][0], phase="idle",
                          timer=0.0, target=None, queue=[], riders=[], down=False, capacity=lift.get("capacity", 1),
                          speed=lift.get("speed", 1.0), door=lift.get("door_time", 3.0)) for L in b.lifts]
        # The street point outside each entrance and the kerb beyond it (Building._kerbs): open ground. A body standing
        # on either is in no one's way; a robot backs out to the kerb to let someone by (refuge).
        self.streets = set(b.approach.values()) | set(b.kerb.values())
        self.metrics = defaultdict(float)
        self.encounters = set()
        self.min_gap = math.inf

    # -- setup
    def street(self, spec):
        """Source nodes for a mission start: the street outside one entrance, every entrance ('outside'), or a node."""
        if spec in ("outside", "street"):
            return [self.b.approach[d] for d in self.b.entrances]
        if spec in self.b.doors and self.b.doors[spec] in self.b.approach:
            return [self.b.approach[self.b.doors[spec]]]
        return [self.b.place(spec)]

    def add_robot(self, cls_name, start, goals, start_at=0.0, dwell=None):
        cls = self.b.classes[cls_name]
        sources = self.street(start)
        r = Agent(f"{cls_name}#{len(self.robots) + 1}", cls, self.b, sources[0])
        r.sources, r.goals, r.start_at = sources, list(goals), start_at
        r.dwell = self.d.get("dwell", 0.0) if dwell is None else dwell
        r.known = None if self.d["information"] == "fleet" else State()
        r.cls_name = cls_name
        self.robots.append(r)
        return r

    def add_person(self, p):
        cls = dict(width=self.d["people"]["width"], depth=0.4, speed=self.d["people"]["speed"], climbs_stairs=True,
                   max_riser=9.0, max_step=9.0, door_access="manual", lift_access="buttons")
        if "at" in p:
            n = self.b.place(p["at"])
            a = Agent(f"person@{p['at']}", cls, self.b, n, person=True)
            a.state, a.start_at, a.leave_at = "standing", p.get("from_t", 0), p.get("to_t", math.inf)
        else:
            a = Agent(f"person {p['from']}->{p['to']}", cls, self.b, self.b.place(p["from"]), person=True)
            a.sources, a.goals, a.start_at, a.leave_at = [a.node], [self.b.place(p["to"])], p.get("start_at", 0), math.inf
        self.people.append(a)

    # -- events
    def apply(self, ev):
        el, st = ev.get("element"), ev.get("state")
        msg = None
        if el and el.startswith("door:"):
            d = self.b.door_id(el[5:])
            self.truth.closed_doors.discard(d)
            self.truth.locked_doors.discard(d)
            if st == "closed":
                self.truth.closed_doors.add(d)
            elif st == "locked":
                self.truth.locked_doors.add(d)
            msg = f"{el[5:]} {st}"
        elif el and el.startswith("stairs:"):
            key = el[7:]
            keys = [k for k in self.b.stair_keys if (k.startswith(key[:-1]) if key.endswith("*") else k == key)]
            if not keys:
                raise ValueError(f"no stair {key!r}")
            for k in keys:
                (self.truth.closed_stairs.add if st == "closed" else self.truth.closed_stairs.discard)(k)
            msg = f"stairs {', '.join(keys)} {st}"
        elif el and (el == "lift" or el.startswith("lift:")):
            names = [c["name"] for c in self.cars if el == "lift" or c["name"] == el[5:]]
            if not names:
                raise ValueError(f"no lift {el[5:]!r}")
            for c in self.cars:
                if c["name"] in names:
                    down = st != "in service"
                    c["down"] = down
                    (self.truth.lifts_down.add if down else self.truth.lifts_down.discard)(c["name"])
                    for a in list(c["queue"]):              # robots waiting for it are told, and plan again
                        c["queue"].remove(a)
                        a.state = "moving"
            msg = f"{', '.join(names)} {st}"
        elif ev.get("area"):
            rid, _ = self.b.room_nodes(ev["area"][5:])
            if st == "slow":
                self.truth.slow[rid] = ev["factor"]
            else:
                self.truth.slow.pop(rid, None)
            msg = f"{ev['area'][5:]} {st}"
        elif ev.get("obstacle"):
            self.place_obstacle(ev["obstacle"])
            msg = f"obstacle {ev['obstacle']['box']}"
        self.log.append((round(self.t, 1), msg))
        for r in self.robots:                          # the fleet tells everyone at once
            if r.known is None and r.state in ("moving", "waiting"):
                self.check_route(r, news=True)

    def place_obstacle(self, ob):
        """Narrow the links whose stretch passes the box: the clearance left is the wider free side (O3 B8). And note
        each link's distance from the box, when under CART_REACH: dynamic_block shuts the ones a class's body would
        touch, so the robot goes round the cart, not through it."""
        x0, y0, x1, y1 = ob["box"]
        # A link is on the cart's storey when its end is nearest that storey's level, as obstacle_spots names it. Within
        # 0.5 m of the level missed Building A's Level 1 (z -0.47, its corridor nodes at 0.19): no link there was narrowed
        # or shut, and the robots drove through the carts (2026-12-18).
        storeys = self.b.storeys
        ob_id = (ob["storey"], *ob["box"])                # this cart, in self.detour
        for k, e in enumerate(self.b.edges):
            (ax, ay, az), (cx, cy, cz) = self.b.xyz[e["a"]], self.b.xyz[e["b"]]
            if not storeys or min(storeys, key=lambda s: abs(s["z"] - az))["name"] != ob["storey"]:
                continue
            gap = segment_box_gap((ax, ay), (cx, cy), ob["box"])
            if gap < CART_REACH:
                self.truth.cart_gap[k] = min(self.truth.cart_gap.get(k, gap), gap)
            L = math.hypot(cx - ax, cy - ay)
            if L == 0:
                continue
            ux, uy = (cx - ax) / L, (cy - ay) / L
            nx_, ny_ = -uy, ux
            corners = [(x0, y0), (x0, y1), (x1, y0), (x1, y1)]
            along = [(px - ax) * ux + (py - ay) * uy for px, py in corners]
            if max(along) < 0 or min(along) > L:
                continue
            lat = [(px - ax) * nx_ + (py - ay) * ny_ for px, py in corners]
            c = e["width"]
            lo, hi = max(min(lat), -c), min(max(lat), c)
            if lo >= hi:
                continue                                   # the box is beside the passage, not in it
            if e["kind"] != "floor":
                free = max(lo + c, c - hi)
                self.truth.narrowed[k] = min(self.truth.narrowed.get(k, c), max(free, 0.0) / 2)
                continue
            # The gap test (student, 2026-12-18, option B): on the axis the link's width is the passage's half free
            # width, wall to wall. The widest gap left beside this cart and any other in the same cross-section is the
            # clearance; a class passes when it is at least its width and a margin each side, and drives through the
            # gap's middle over the boxes' stretch (self.detour, Agent.pos).
            boxes = self.cart_boxes.setdefault(k, []) + [(lo, hi, max(min(along), 0.0), min(max(along), L))]
            self.cart_boxes[k] = boxes
            edges_, f0, f1, at = sorted((b0, b1) for b0, b1, _, _ in boxes), -c, -c, -c
            for b0, b1 in edges_ + [(c, c)]:             # the free stretches of [-c, c] between the boxes
                if b0 - at > f1 - f0:
                    f0, f1 = at, b0
                at = max(at, b1)
            self.truth.narrowed[k] = max(f1 - f0, 0.0) / 2
            mid, centre = (f0 + f1) / 2, sum(along) / 4
            if 0.0 <= centre <= L:                         # the link through the cart's middle sets the way past it
                cx_, cy_ = ax + ux * centre, ay + uy * centre
                self.detour[ob_id] = (cx_, cy_, az, ux, uy, nx_ * mid, ny_ * mid, (max(along) - min(along)) / 2, k)
                for other, d in self.detour.items():       # a cart beside it on the same link: the gap left is shared
                    if d[8] == k:
                        self.detour[other] = d[:5] + (nx_ * mid, ny_ * mid) + d[7:]
        for a in self.people + self.robots:
            a.detour = self.detour

    # -- robots
    def view(self, r):
        return self.truth if r.known is None else r.known

    def start(self, r):
        r.state = "moving"
        self.next_goal(r)

    def next_goal(self, r):
        if not r.goals:
            r.state = "done"
            return
        r.goal = r.goals[0]
        if "solo" not in r.stats:
            # Undisturbed time, taken before the first plan: if something is already closed and the first plan finds no
            # route, it must still be known, or LATE can't be judged (SC05's C1 passed for want of it, 2026-11-28).
            sources = r.sources if r.i == 0 and len(r.path) == 1 else [r.path[-1]]
            r.stats["solo"] = plan(self.b, r.cls, State(), sources, [r.goal])[1]
        self.replan(r, first=True)

    def replan(self, r, first=False):
        # A robot that hasn't set off yet plans from every source, also on a retry. Retries planned from path[0], the
        # first source listed, whatever the first plan would pick: on Building A the street at z 12.38, with no way to
        # the flats, so N5 waited there 600 s and failed NO_ROUTE though its door reopened at 60 s (2026-12-18).
        unstarted = r.i == 0 and len(r.path) == 1 and r.s == 0 and r.path[0] in r.sources
        sources = r.sources if unstarted else [r.path[r.i] if r.s == 0 else r.path[min(r.i + 1, len(r.path) - 1)]]
        if not first:
            r.stats["replans"] += 1
            if r.s > 0 and r.i < len(r.path) - 1:            # finish the link it is on first
                sources = [r.path[r.i + 1]]
        path, cost = plan(self.b, r.cls, self.view(r), sources, [r.goal])
        if path is None:
            if r.waiting_for != "route":
                self.log.append((round(self.t, 1), f"{r.name}: no route now; waits, retrying every {self.d['retry']:.0f} s"))
            r.state, r.retry_at = "waiting", self.t + self.d["retry"]
            r.waiting_for = "route"
            return False
        if not first:
            self.log.append((round(self.t, 1), f"{r.name} re-plans ({cost:.0f} s to go)"))
        if not first and r.s > 0 and r.i < len(r.path) - 1:
            path = [r.path[r.i]] + path
        else:
            r.s = 0.0
        if unstarted and (first or not r.arrived):
            r.node = path[0]
            r.travelled_nodes = [path[0]]          # the source it actually leaves from, not the first listed
        r.path, r.i = path, 0
        r.state = "moving"
        r.waiting_for = None
        if not self.can_turn(r, path):
            return False
        if first and "solo" not in r.stats:
            # Undisturbed: nothing closed, nothing slow, so a slow area or a closure shows as delay.
            r.stats["solo"] = plan(self.b, r.cls, State(), sources, [r.goal])[1]
        return True

    def can_turn(self, r, path):
        """True if r can set off on path: it needn't turn round, or it can, within reversing reach (P2). Otherwise it
        fails here with NO_TURN and the widest place it had."""
        h = getattr(r, "heading", None)
        if r.person or h is None or len(path) < 2:
            return True
        p0 = self.b.xyz[path[0]]
        ahead = next((self.b.xyz[n] for n in path[1:] if math.dist(p0[:2], self.b.xyz[n][:2]) >= 0.4), None)
        if ahead is None:
            return True
        dx, dy = ahead[0] - p0[0], ahead[1] - p0[1]
        d = math.hypot(dx, dy)
        if (dx * h[0] + dy * h[1]) / d > math.cos(math.radians(REVERSE_ANGLE)):
            return True                                  # not a turn round
        need = r.cls.get("turning_diameter", r.width) + 2 * self.b.margin
        reach = r.depth + REVERSE_EXTRA
        along, widest = 0.0, 0.0
        for k, n in enumerate(path):
            if k:
                along += math.dist(self.b.xyz[path[k - 1]], self.b.xyz[n])
            if along > reach:
                break
            widest = max(widest, 2 * self.b.node_clear[n])
            if 2 * self.b.node_clear[n] >= need - 1e-9:
                if along > 0.05:
                    self.log.append((round(self.t, 1), f"{r.name} backs {along:.1f} m and turns round"))
                return True
        r.state, r.fail_kind = "failed", "NO_TURN"
        r.reason = f"can't turn round: needs {need:.2f} m, widest within {reach:.1f} m back is {widest:.2f} m (P2)"
        self.log.append((round(self.t, 1), f"{r.name} {r.reason}"))
        return False

    def check_route(self, r, news=False):
        """Re-plan if the rest of the path uses something blocked in what the robot knows."""
        st = self.view(r)
        for j in range(r.i, len(r.path) - 1):
            a, c = r.path[j], r.path[j + 1]
            k = next(k for m, k in self.b.adj[a] if m == c)
            if dynamic_block(self.b, k, r.cls, st)[0]:
                self.replan(r)
                return

    def sense(self, r):
        """Onboard information: learn the true state of the links within sense range ahead (O3 §1)."""
        if r.known is None:
            return
        changed = False
        for along, pa, pc, k in r.ahead(self.d["sense_range"]):
            if k is None:
                continue
            e = self.b.edges[k]
            for d in (e["door"],) if e["door"] else ():
                for kind, setname in (("closed", "closed_doors"), ("locked", "locked_doors")):
                    truth, know = getattr(self.truth, setname), getattr(r.known, setname)
                    if (d in truth) != (d in know):
                        (know.add if d in truth else know.discard)(d)
                        changed = True
            st = self.b.stair_of.get(k)
            if st and (st in self.truth.closed_stairs) != (st in r.known.closed_stairs):
                (r.known.closed_stairs.add if st in self.truth.closed_stairs else r.known.closed_stairs.discard)(st)
                changed = True
            if k in self.truth.cart_gap and k not in r.known.cart_gap:
                r.known.cart_gap[k] = self.truth.cart_gap[k]
                changed = True
            if k in self.truth.narrowed and k not in r.known.narrowed:
                r.known.narrowed[k] = self.truth.narrowed[k]
                changed = True
            for rm in (self.b.room[e["a"]], self.b.room[e["b"]]):
                if rm in self.truth.slow and rm not in r.known.slow:
                    r.known.slow[rm] = self.truth.slow[rm]
        if changed:
            self.log.append((round(self.t, 1), f"{r.name} sees a change ahead"))
            self.check_route(r)

    def blocker(self, a, step):
        """(the agent a's body can't get past within its look-ahead, or None, the slowest speed factor near people)."""
        pa = a.pos()
        factor, worst = 1.0, None
        reach = a.depth / 2 + LOOK_GAP + step + 1.5
        segs = a.ahead(reach)
        for o in self.robots + self.people:
            if o is a or o.state in ("done", "failed", "gone", "riding") or a.ghost.get(o.name, 0) > self.t:
                continue
            if o.state == "idle" and (o.person or self.b.room[o.node] is None):
                continue                     # not started: on the street (or not yet arrived), not in anyone's way
            if o.s == 0 and o.path[o.i] in self.streets:
                continue                     # stood on the street, outside: room to walk round it
            if a.rounding.get(o.name, 0) > self.t:
                continue                     # passing o on its own side of the line (go_round)
            po = o.pos()
            if abs(po[2] - pa[2]) > 1.0 or math.dist(po[:2], pa[:2]) > reach + 2.5:
                continue
            gap_c = math.dist(po[:2], pa[:2])
            if o.person and not a.person:
                if gap_c <= self.d["people"]["slow_within"]:
                    factor = min(factor, PEOPLE_SLOW)
                    self.encounters.add((a.name, o.name))
            best, narrowest = None, math.inf
            for j, (along, p1, p2, k) in enumerate(segs):
                lat, s_in = seg_point(po, p1, p2)
                if lat < (a.width + o.width) / 2 + 0.05:
                    # Where o is: the links around the point a would pass it (SC07: not the link under a, still the
                    # wide corridor; SC08: not a's own doorway behind it).
                    for _, _, _, k2 in segs[max(j - 1, 0):j + 3]:
                        if k2 is not None:
                            narrowest = min(narrowest, self.view(a).narrowed.get(k2, self.b.edges[k2]["width"]))
                    best = (along + s_in, lat, k)
                    break
            if best is None:
                continue
            along, lat, k = best
            if along <= 0 or along > (a.depth + o.depth) / 2 + LOOK_GAP + step:
                continue
            # The narrowest link between the two, not the one a stands on: at SC07's pinch the link under C7 was still
            # the wide corridor, so it judged the pinch passable and walked in (2026-11-28).
            clr = narrowest if narrowest < math.inf else 0.0
            spare = 2 * clr - a.width - o.width
            if spare >= PASS_MARGIN - 1e-9 and not (o.state in ("moving",) and self.same_way(a, o)):
                if o.person and not a.person:
                    self.min_gap = min(self.min_gap, spare)
                    if spare < NEAR_MISS_GAP:
                        self.metrics["near_misses"] += 1
                        a.stats["near_misses"] += 1
                if self.go_round(a, o):
                    continue                                 # wide enough to pass side by side: it goes round o
            worst = o
            break
        return worst, factor

    def go_round(self, a, o):
        """True if a passes o on the graph, each on its own side of the line they share: a's path from ROUND_BEHIND m
        back to ROUND_AHEAD m past o. Within the zone where they pass, a keeps to nodes on its right of the line and a
        robot o to nodes on its own right (a's left), each at least half the gap the two need, (wa + wo) / 2 +
        PASS_MARGIN / 3, so they pass that far apart; a person, or a body not moving, keeps its place and a takes the
        whole gap. Each rejoins its own path past the zone. False (a waits; the pull-over rule then decides) if the
        graph has no such way, or it would add over ROUND_EXTRA m, or a tried under ROUND_RETRY s ago.
        Before this both stayed on one line and a pass in a 1.30 m corridor was one robot driving through the other;
        drawn stepped aside instead, they were drawn off the grid, into the walls (Building A, 2026-12-07)."""
        if a.state != "moving" or a.i >= len(a.path) - 1 or self.t - a.round_at.get(o.name, -math.inf) < ROUND_RETRY:
            return False
        a.round_at[o.name] = self.t
        xyz, gap = self.b.xyz, (a.width + o.width) / 2 + PASS_MARGIN / 3
        # the shared line: a's path from ROUND_BEHIND m back to ROUND_AHEAD m past o, its points with their along
        pts, run = [a.pos()], 0.0
        for n in reversed(a.path[:a.i + 1]):
            run += math.dist(pts[0], xyz[n])
            pts.insert(0, xyz[n])
            if run > ROUND_BEHIND:
                break
        origin = run
        for n in a.path[a.i + 1:]:
            pts.append(xyz[n])
            if math.dist(pts[-1], o.pos()) > ROUND_AHEAD and len(pts) > 3:
                break
        line, acc = [], -origin
        for p1, p2 in zip(pts, pts[1:]):
            line.append((acc, p1, p2))
            acc += math.dist(p1, p2)

        def place(q):
            """(along a's line from a, offset to a's right) of point q."""
            d, best = math.inf, (0.0, 0.0)
            for s0, p1, p2 in line:
                lat, s_in = seg_point(q, p1, p2)
                if lat < d:
                    cross = (p2[0] - p1[0]) * (q[1] - p1[1]) - (p2[1] - p1[1]) * (q[0] - p1[0])
                    d, best = lat, (s0 + s_in, -lat if cross > 0 else lat)
            return best

        at_o = place(o.pos())[0]
        lo, hi = -gap - 0.5, at_o + gap + 0.5          # the zone they pass in, along a's line
        both = o.state == "moving" and not o.person and o.i < len(o.path) - 1
        need_a = gap / 2 if both else gap
        zone = {}
        for n in self.b.nodes_near(a.pos(), hi + 1.5):
            if abs(xyz[n][2] - a.pos()[2]) < 1.0:
                al, off = place(xyz[n])
                if lo <= al <= hi:
                    zone[n] = off

        def way(x, keep, back):
            """x's path through the zone over nodes where keep(offset), rejoining its own path at back(along), or None."""
            rest = x.path[x.i + 1:]
            j = next((j for j, n in enumerate(rest) if n not in zone and back(place(xyz[n])[0])), None)
            if j is None:
                return None
            avoid = {n for n, off in zone.items() if not keep(off)} - {rest[0]}
            w, _ = plan(self.b, x.cls, State() if x.person else self.view(x), [rest[0]], [rest[j]], avoid=avoid)
            if w is None:
                return None
            length = lambda p: sum(math.dist(xyz[u], xyz[v]) for u, v in zip(p, p[1:]))
            if length(w) > length(rest[:j + 1]) + ROUND_EXTRA:
                return None
            return x.path[:x.i + 1] + w + rest[j + 1:]

        mine = way(a, lambda off: off >= need_a, lambda al: al > hi)
        theirs = way(o, lambda off: off <= -gap / 2, lambda al: al < lo) if both and mine else None
        if both and theirs is None:                    # o can't move over: a takes the whole gap alone
            both, mine = False, way(a, lambda off: off >= gap, lambda al: al > hi)
        if mine is None:
            return False
        until = self.t + (hi - lo) / min(a.cls["speed"], o.cls["speed"]) + 5.0
        a.path, a.rounding[o.name] = mine, until
        if both:
            o.path, o.rounding[a.name], o.round_at[a.name] = theirs, until, self.t
        self.metrics["go_rounds"] += 1
        self.log.append((round(self.t, 1), f"{a.name} and {o.name} keep to their sides to pass" if both
                         else f"{a.name} goes round {o.name}"))
        return True

    def stretch_here(self, a):
        k = a.edge_now()
        return self.b.stretch_of.get(k) if k is not None else None

    def release(self, a):
        """Drop a's hold on any stretch it has left (and isn't about to enter)."""
        here = self.stretch_here(a)
        for st in [st for st, h in self.holders.items() if a in h]:
            if st != here and st != getattr(a, "pending", None):
                del self.holders[st][a]
        if here is not None and a not in self.holders[here]:
            self.holders[here][a] = None              # inside without asking: it started there, or was let through
        if here is not None and getattr(a, "pending", None) == here:
            a.pending = None

    def reserve(self, a):
        """True if a may go on: the next single-file stretch on its path within a body's length is free for it.

        Free: nobody holds it, or everyone holding it entered by the same node as a (they go one way, a follows).
        A person always gets it (robots give way). After RESERVE_WAIT s a robot goes in anyway and the deadlock rule
        decides, so a stretch held by someone stuck elsewhere can't gridlock the fleet.
        """
        here = self.stretch_here(a)
        for along, p1, p2, k in a.ahead(a.depth / 2 + LOOK_GAP + a.cls["speed"] * self.dt):
            st = self.b.stretch_of.get(k) if k is not None else None
            if st is None or st == here:
                continue
            entry = next((n for n in a.path[a.i:] if self.b.xyz[n] == p1), None)
            others = {o: e for o, e in self.holders[st].items() if o is not a and o.state not in ("done", "failed", "gone")}
            if a.person or not others or all(e == entry and e is not None for e in others.values()) \
                    or a.yield_run >= RESERVE_WAIT:
                self.holders[st][a] = entry
                a.pending = st
                return True
            if a.yield_run == 0:
                self.log.append((round(self.t, 1), f"{a.name} waits: single file ahead, {', '.join(o.name for o in others)} in it"))
            return False
        return True

    def same_way(self, a, o):
        """True if o moves along a's path in a's direction (a follows it rather than passes it)."""
        if o.i >= len(o.path) - 1:
            return False
        ahead = {n: j for j, n in enumerate(a.path[a.i:])}
        here, nxt = ahead.get(o.path[o.i]), ahead.get(o.path[o.i + 1])
        # Both of o's next two points on a's path, in a's order. Only "next point on a's path" took a robot coming
        # straight at a along a's own route for one going a's way (SC08, 2026-11-28).
        return here is not None and nxt is not None and nxt > here

    def refuge(self, r, other):
        """A path to the nearest point wide enough for r and other side by side, not through other, or None."""
        need = (r.width + other.width + PASS_MARGIN) / 2
        po = other.pos()
        avoid = {n for n in range(len(self.b.xyz)) if math.dist(self.b.xyz[n], po) < (r.width + other.width) / 2 + 0.3}
        here = r.path[r.i]
        # Beside the other's route, not on it: a wide point at the mouth of the other's doorway still blocks it
        # (SC08, 2026-11-28: C7 pulled over to the corridor point outside the store door, three times).
        rest = [(self.b.xyz[a], self.b.xyz[c]) for a, c in zip(other.path[other.i:], other.path[other.i + 1:])]
        clear_of = (r.width + other.width) / 2 + 0.1
        # On its own side of the other (nearer itself than the other): the wide points past the other are reached only
        # through it (the vestibule's lobby side, 07's N3).
        pr = r.pos()
        wide = [n for n in range(len(self.b.xyz)) if self.b.node_clear[n] >= need and n not in avoid
                and math.dist(self.b.xyz[n], pr) <= REFUGE_REACH
                and math.dist(self.b.xyz[n][:2], pr[:2]) < math.dist(self.b.xyz[n][:2], po[:2])
                and abs(self.b.xyz[n][2] - po[2]) < 1.0
                and all(seg_point(self.b.xyz[n], p1, p2)[0] >= clear_of for p1, p2 in rest
                        if abs(p1[2] - self.b.xyz[n][2]) < 1.0)]
        # Out on the street, at the kerb beside the doorway, even where the other is walking out (Building A R195, the
        # 0.98 m corridor inside the entrance: C5 waited at its mouth, the person walking out met it there, no point
        # inside was wide enough, and they went through each other, a COLLISION, 2026-12-07).
        wide += [n for n in self.b.kerb.values() if n not in avoid and math.dist(self.b.xyz[n], pr) <= REFUGE_REACH
                 and math.dist(self.b.xyz[n][:2], pr[:2]) < math.dist(self.b.xyz[n][:2], po[:2])]
        # A path through the other is no refuge. avoid only drops points near it, and a long medial link can jump them:
        # in the synthetic building's vestibule the way to the lobby ran 0.9 -> 3.2 m straight through a person at 1.8 m,
        # and the robot "pulled over" into them every 6 s for 600 s (07's N3, 2026-11-29). Next nearest, up to REFUGE_TRIES.
        body = (r.width + other.width) / 2
        wide = set(wide)
        for _ in range(REFUGE_TRIES):
            if not wide:
                return None
            path, _ = plan(self.b, r.cls, self.truth, [here], wide, avoid=avoid)
            if path is None:
                return None
            if all(seg_point(po, self.b.xyz[a], self.b.xyz[c])[0] >= body for a, c in zip(path, path[1:])
                   if abs(self.b.xyz[a][2] - po[2]) < 1.0):
                return path
            wide.discard(path[-1])
        return None

    def resolve_deadlock(self, a, o):
        """Two agents waiting on each other: one pulls over (a robot gives way to a person), else an overlap."""
        self.metrics["deadlocks"] += 1
        order = [a, o] if (o.person or not a.person) else [o, a]
        if o.person and a.person:
            order = [a, o]
        for y, p in ([order[0], order[1]], [order[1], order[0]]):
            if y.person:
                continue
            path = self.refuge(y, p)
            if path:
                # A single-file stretch y booked but hasn't entered is given up: kept, the one y pulled over for waited
                # at its mouth for a stretch nobody was in, and y waited for it (Building A, C5 to F9, N4, 2026-12-07).
                st = getattr(y, "pending", None)
                if st is not None and st != self.stretch_here(y):
                    self.holders[st].pop(y, None)
                    y.pending = None
                y.path, y.i, y.s, y.state, y.refuge_from = path, 0, 0.0, "refuge", p
                y.waiting_for, y.wait_run = None, 0.0
                self.metrics["pullovers"] += 1
                self.log.append((round(self.t, 1), f"{y.name} pulls over for {p.name}"))
                return
        a.ghost[o.name] = self.t + 5.0
        o.ghost[a.name] = self.t + 5.0
        self.metrics["overlaps"] += 1
        a.stats["overlaps"] += 1
        o.stats["overlaps"] += 1
        self.log.append((round(self.t, 1), f"{a.name} and {o.name}: no room to pull over; overlap counted"))

    def advance(self, a, dist):
        """Move a along its path by dist; returns True when it reaches the path's end."""
        while dist > 0 and a.i < len(a.path) - 1:
            L = math.dist(self.b.xyz[a.path[a.i]], self.b.xyz[a.path[a.i + 1]])
            k = a.edge_now()
            if k is not None and self.b.edges[k]["kind"] == "lift" and a.s == 0:
                return False                             # at the lift door: the car takes it from here
            if k is not None and not a.person:
                blk, _ = dynamic_block(self.b, k, a.cls, self.truth)
                if blk and a.s == 0:                    # the link it is about to take is closed: it finds out here
                    if a.known is not None:
                        self.sense(a)
                    else:
                        self.replan(a)
                    return False
            if L > 1e-6:
                pa, pc = self.b.xyz[a.path[a.i]], self.b.xyz[a.path[a.i + 1]]
                hx, hy = pc[0] - pa[0], pc[1] - pa[1]
                h = math.hypot(hx, hy)
                if h > 1e-6:
                    a.heading = (hx / h, hy / h)
            if a.s + dist < L:
                a.s += dist
                a.stats["distance"] += dist
                return False
            dist -= L - a.s
            a.stats["distance"] += L - a.s
            if k is not None and not a.person and self.b.edges[k]["door"] in self.truth.closed_doors:
                a.stats["doors_opened"] += 1
                a.stats["wait"] += OPEN_DOOR_S / 2
                a.hold_until = self.t + OPEN_DOOR_S / 2
                a.i += 1
                a.s = 0.0
                a.travelled_nodes.append(a.path[a.i])
                return a.i >= len(a.path) - 1
            a.i += 1
            a.s = 0.0
            a.travelled_nodes.append(a.path[a.i])
        return a.i >= len(a.path) - 1

    def step_agent(self, a):
        if a.person:
            if a.state == "standing":
                if self.t >= a.leave_at:
                    a.state = "gone"
                return
            if a.state == "idle" and self.t >= a.start_at:
                # a route given (06's N3: the robot's own, walked back out) is walked as it is, not planned
                path = getattr(a, "route", None) or plan(self.b, a.cls, State(), a.sources, a.goals)[0]
                a.path, a.i, a.s, a.state = path or [a.node], 0, 0.0, "moving"
            if a.state != "moving":
                return
        else:
            if a.state == "idle":
                if self.t >= a.start_at:
                    self.start(a)
                return
            if a.state in ("done", "failed"):
                return
            if a.state == "dwelling":
                if self.t >= a.dwell_until:
                    a.goals.pop(0)
                    a.arrived.append(round(self.t, 1))
                    if a.goals:
                        a.sources = [a.path[-1]]
                        a.i, a.path, a.s = 0, [a.path[-1]], 0.0
                        a.state = "moving"
                        self.next_goal(a)
                    else:
                        a.state = "done"
                return
            if getattr(a, "hold_until", 0) > self.t:
                return
            if a.state == "waiting" and a.waiting_for == "route":
                if self.t >= a.retry_at:
                    if a.known is not None:                       # onboard: forget what it hasn't seen lately
                        a.known = State()
                    a.stats["retries"] += 1
                    self.replan(a, first=False)
                a.stats["wait"] += self.dt
                return
            self.sense(a)
            if a.state == "waiting" and a.waiting_for == "route":
                return
            if a.state in ("lift", "riding"):
                a.stats["lift_wait" if a.state == "lift" else "lift_ride"] += self.dt
                if a.state == "lift":
                    a.stats["wait"] += self.dt
                    a.wait_where[self.b.room[a.path[a.i]]] += self.dt
                return
            k = a.edge_now()
            if k is not None and self.b.edges[k]["kind"] == "lift" and a.s == 0 and a.state == "moving":
                car = self.cars[self.b.edges[k]["lift"]]
                if car["down"]:
                    self.check_route(a)
                    return
                a.state, a.call = "lift", (a.path[a.i], a.path[a.i + 1])
                car["queue"].append(a)
                a.stats["lift_rides"] += 1
                self.log.append((round(self.t, 1), f"{a.name} calls {car['name']} at {self.storey_name(a.path[a.i])}"))
                return
        step = a.cls["speed"] * self.dt
        self.release(a)
        if a.state == "moving" and not self.reserve(a):
            a.stats["wait"] += self.dt                 # single file: wait on wide floor until the stretch ahead is free
            a.wait_where[self.b.room[a.path[a.i]]] += self.dt
            a.yield_run += self.dt
            return
        a.yield_run = 0.0
        o, factor = self.blocker(a, step)
        if o is not None:
            if a.waiting_for is not o:
                a.waiting_for, a.wait_run = o, 0.0
            a.wait_run += self.dt
            a.stats["wait"] += self.dt
            a.wait_where[self.b.room[a.path[a.i]]] += self.dt
            if a.state == "refuge":
                return
            if o.waiting_for is a and a.wait_run >= self.d["deadlock_after"] and o.wait_run >= self.d["deadlock_after"]:
                self.resolve_deadlock(a, o)
            elif a.wait_run >= STUCK_S and not (o.person and o.state == "standing") and o.state != "dwelling":
                # Not mutual but going nowhere: a chain of three, or a robot parked behind another. Treated as a
                # standoff, so a fleet can't gridlock (seed 1 of SC18 did, every robot waiting 500 s+, 2026-11-28).
                a.wait_run = 0.0
                self.resolve_deadlock(a, o)
            elif o.person and o.state == "standing":
                pass
            return
        a.waiting_for, a.wait_run = None, 0.0
        if a.state == "refuge":
            p = a.refuge_from
            done = a.i >= len(a.path) - 1
            if not done:
                self.advance(a, step * factor)
                return
            a.refuge_wait = getattr(a, "refuge_wait", 0.0) + self.dt
            # Gone by: came within 2.5 m, then away again. "Over 2.5 m away" alone let a robot leave its spot at once
            # when the other was still waiting further back, and the two met again, pull-over after pull-over to the
            # time limit (Building A, C5 to F9, a C5 coming the other way, 2026-12-07).
            close = math.dist(p.pos(), a.pos()) <= 2.5
            a.refuge_met = getattr(a, "refuge_met", False) or close
            if p.state in ("done", "failed", "gone") or (a.refuge_met and not close) or a.refuge_wait > REFUGE_WAIT:
                a.state, a.refuge_from, a.refuge_wait, a.refuge_met = "moving", None, 0.0, False
                self.replan(a)
            else:
                a.stats["wait"] += self.dt
            return
        k = a.edge_now()
        if k is not None and self.b.edges[k]["kind"] == "stair":
            factor *= STAIR_SPEED if not a.person else 1.0
        if k is not None:
            rooms = {self.b.room[self.b.edges[k]["a"]], self.b.room[self.b.edges[k]["b"]]}
            factor *= min([self.truth.slow[r] for r in rooms if r in self.truth.slow] or [1.0])
        if self.advance(a, step * factor):
            if a.person:
                a.state = "gone"
                return
            if a.path[-1] == a.goal:
                a.state, a.dwell_until = "dwelling", self.t + a.dwell
                if getattr(a, "returns", False) and "arrived" in a.stats:
                    # back at the street it set off from: the delivery's time and goal stay the front door's
                    a.stats["returned"] = round(self.t, 1)
                    self.log.append((round(self.t, 1), f"{a.name} returns to the street"))
                else:
                    a.stats["arrived"], a.stats["there_m"] = round(self.t, 1), round(a.stats["distance"], 1)
                    # the street it actually left from, not the first entrance listed: on Building A C6 came in at
                    # the back entrance and went home by the main one (2026-11-30)
                    a.delivery_goal, a.delivery_sources = a.goal, a.travelled_nodes[:1]
                    if getattr(a, "returns", False):
                        a.goals[-1] = a.travelled_nodes[0]
                    self.log.append((round(self.t, 1), f"{a.name} delivers"))

    def run(self):
        limit = self.d["time_limit"]
        ev = list(self.events)
        for a in self.robots + self.people:           # whoever starts parked in a single-file stretch holds it
            if a.state in ("idle", "standing") and self.b.room[a.node] is not None:
                for m, k in self.b.adj[a.node]:
                    st = self.b.stretch_of.get(k)
                    if st is not None and self.b.node_clear[a.node] < self.b.single_file:
                        self.holders[st][a] = None
        while self.t <= limit:
            while ev and ev[0]["t"] <= self.t + 1e-9:
                self.apply(ev.pop(0))
            for car in self.cars:
                self.step_car(car)
            for a in self.people + self.robots:
                self.step_agent(a)
            if self.t >= self.next_frame - 1e-9:
                self.record()
                self.next_frame += TRACE_STEP
            if all(r.state in ("done", "failed") for r in self.robots):
                self.record()
                break
            self.t += self.dt
        for r in self.robots:
            if r.state not in ("done",):
                if getattr(r, "fail_kind", None) == "NO_TURN":
                    continue
                r.fail_kind = "NO_ROUTE" if r.waiting_for == "route" else "TIMEOUT"
                r.state = "failed"
                r.reason = why_not(self.b, r.cls, self.truth, r.sources if r.i == 0 else [r.path[r.i]], [r.goal])
                self.log.append((round(self.t, 1), f"{r.name} gives up: {r.reason}"))
        return self

    def fail_modes(self, row, r):
        """[fail mode] a robot hit, in FAIL_MODES order (O3 §4). LATE and WASTED are judged on one-delivery missions only:
        a fleet robot's undisturbed time and needed distance aren't defined over five deliveries."""
        ok = {**self.d.get("success", {}), **self.sc.get("success", {})}
        single = len(r.arrived) <= (2 if getattr(r, "returns", False) else 1) and not r.goals[1:]   # a return isn't a delivery
        modes = []
        if not row["delivered"]:
            modes.append(getattr(r, "fail_kind", "TIMEOUT"))
        if row["overlaps"]:
            modes.append("COLLISION")
        if row["near_misses"]:
            modes.append("NEAR_MISS")
        solo = r.stats.get("solo")
        # LATE: over late_factor x the undisturbed time AND at least late_grace s late. A ratio alone fails short trips
        # on any wait (SC08: a 4 s trip into the store, 10 s waiting for the robot coming out, "2.5 x late").
        if single and row["delivered"] and solo and row["arrived"] > ok.get("late_factor", 2.0) * solo \
                and row["arrived"] - solo > ok.get("late_grace", 30.0):
            modes.append("LATE")
        if single and row["delivered"] and row["wasted_distance"] > ok.get("max_wasted", 30.0):
            modes.append("WASTED")
        if row["waits"] > ok.get("max_wait", 120.0):
            modes.append("STUCK")
        return modes

    def storey_name(self, n):
        z = self.b.xyz[n][2]
        st = [s for s in self.b.storeys if s["z"] <= z + 0.45]
        return st[-1]["name"] if st else "?"

    def step_car(self, car):
        """One step of a lift car (O3 B6): first come first served; at a stop it lets riders out, lets callers in (up to
        its capacity), and holds the doors for two door times (open, close) before it moves on."""
        if car["down"]:
            return
        if car["phase"] == "idle":
            if car["riders"]:
                car["target"] = car["zs"][car["stops"].index(car["riders"][0].call[1])]
            elif car["queue"]:
                car["target"] = car["zs"][car["stops"].index(car["queue"][0].call[0])]
            else:
                return
            car["phase"] = "moving"
        if car["phase"] == "moving":
            dz = car["target"] - car["z"]
            step = car["speed"] * self.dt
            if abs(dz) > step:
                car["z"] += math.copysign(step, dz)
                return
            car["z"] = car["target"]
            stop = car["stops"][car["zs"].index(car["target"])]
            for a in [r for r in car["riders"] if r.call[1] == stop]:      # out
                car["riders"].remove(a)
                a.in_lift, a.state = None, "moving"
                a.i += 1
                a.s = 0.0
                a.travelled_nodes.append(a.path[a.i])
                self.log.append((round(self.t, 1), f"{a.name} leaves {car['name']} at {self.storey_name(stop)}"))
            for a in [q for q in car["queue"] if q.call[0] == stop][:max(car["capacity"] - len(car["riders"]), 0)]:   # in
                car["queue"].remove(a)
                car["riders"].append(a)
                a.in_lift, a.state = car, "riding"
                self.log.append((round(self.t, 1), f"{a.name} boards {car['name']} at {self.storey_name(stop)}"))
            car["phase"], car["timer"] = "doors", 2 * car["door"]
            return
        if car["phase"] == "doors":
            car["timer"] -= self.dt
            if car["timer"] <= 0:
                car["phase"] = "idle"

    STATES = ["idle", "moving", "waiting", "refuge", "dwelling", "done", "failed", "standing", "gone", "lift", "riding"]

    def record(self):
        """One frame for the viewer: every agent's position and state now."""
        cars = [[round(c["x"], 2), round(c["y"], 2), round(c["z"], 2),
                 self.STATES.index("gone" if c["down"] else "moving" if c["phase"] == "moving" else "idle")] for c in self.cars]
        self.frames.append([round(self.t, 1), [[round(p[0], 2), round(p[1], 2), round(p[2], 2), self.STATES.index(a.state)]
                                               for a in self.people + self.robots for p in (a.pos(),)] + cars])

    def trace(self):
        """{agents, frames, log, states}: everything the viewer draws for this run."""
        return dict(states=self.STATES, frames=self.frames, log=self.log,
                    agents=[dict(name=a.name, cls=None if a.person else a.cls_name, person=a.person,
                                 width=a.width, depth=a.depth) for a in self.people + self.robots]
                    + [dict(name=c["name"], cls=None, person=False, lift=True, width=1.1, depth=1.5) for c in self.cars])

    # -- results
    def result(self):
        out = []
        for r in self.robots:
            goal = getattr(r, "delivery_goal", r.goal)        # a robot that returns is judged on its delivery
            goal_name = self.b.label(next((d for d, n in self.b.door_node.items() if n == goal), None)) \
                if goal in self.b.door_node.values() else self.b.label(self.b.room[goal])
            passed = {self.b.label(self.b.edges[k]["door"]) for a, c in zip(r.travelled_nodes, r.travelled_nodes[1:])
                      for m, k in self.b.adj[a] if m == c and self.b.edges[k]["door"]}
            solo = r.stats.get("solo")
            arrived = r.stats.get("arrived")
            final, _ = plan(self.b, r.cls, State(), getattr(r, "delivery_sources", r.sources[:1]), [goal]) if r.state == "done" else (None, None)
            need = sum(math.dist(self.b.xyz[a], self.b.xyz[c]) for a, c in zip(final, final[1:])) if final else 0.0
            need *= 2 if getattr(r, "returns", False) else 1  # there and back
            out.append(dict(
                robot=r.name, cls=r.cls_name, goal=goal_name, delivered=r.state == "done", arrived=arrived,
                returned=r.stats.get("returned"), there_m=r.stats.get("there_m"),
                delay=round(arrived - solo, 1) if arrived is not None and solo is not None else None,
                distance=round(r.stats["distance"], 1),
                wasted_distance=round(max(r.stats["distance"] - need, 0.0), 1) if r.state == "done" else round(r.stats["distance"], 1),
                waits=round(r.stats["wait"], 1), replans=int(r.stats["replans"]), doors_opened=int(r.stats["doors_opened"]),
                lift_rides=int(r.stats["lift_rides"]), lift_wait=round(r.stats["lift_wait"], 1), lift_ride=round(r.stats["lift_ride"], 1),
                via=sorted(passed), reason=r.reason, overlaps=int(r.stats["overlaps"]), near_misses=int(r.stats["near_misses"]),
                wait_where={self.b.label(k): round(v, 1) for k, v in sorted(r.wait_where.items(), key=lambda kv: -kv[1])[:3]}))
        for row, r in zip(out, self.robots):
            row["modes"] = self.fail_modes(row, r)
            row["outcome"] = "PASS" if not row["modes"] else "FAIL:" + row["modes"][0]
        return dict(robots=out, overlaps=int(self.metrics["overlaps"]), deadlocks=int(self.metrics["deadlocks"]),
                    pullovers=int(self.metrics["pullovers"]), near_misses=int(self.metrics["near_misses"]),
                    encounters=len(self.encounters), min_gap_to_people=None if self.min_gap == math.inf else round(self.min_gap, 2),
                    time=round(self.t, 1), log=self.log[:60], trace=self.trace())


# ---------------------------------------------------------------- scenarios

def classes_in(key):
    """'C4' -> ['C4']; 'C1..C5' -> ['C1', ..., 'C5']."""
    m = re.fullmatch(r"C(\d)\.\.C(\d)", key)
    return [f"C{i}" for i in range(int(m[1]), int(m[2]) + 1)] if m else [key]


def missions_of(b, sc):
    """[(class, start, [goals], start_at, dwell)] from a scenario's missions, expanding the 'C1..C7 each ...' form."""
    ms = sc.get("missions", [])
    if isinstance(ms, str):
        m = re.match(r"(C\d\.\.C\d) each from (.+?) to (.+)$", ms)
        if not m:
            return None
        return [(c, m[2], [m[3]], 0.0, None) for c in classes_in(m[1])]
    return [(m["robot"], m["from"], m["to"] if isinstance(m["to"], list) else [m["to"]], m.get("start_at", 0.0), m.get("dwell"))
            for m in ms]


def what_if(b, sc):
    """Apply a scenario's building change (O3 §5.1 what-if) and return how to undo it. Now: {"add_lift": "<room name>",
    "serves": [storeys]} puts a lift in that room on each storey, its stop the room's most open floor point."""
    n_lifts, n_edges = len(b.lifts), len(b.edges)
    ch = sc.get("change") or {}
    if ch.get("add_lift"):
        stops = []
        for storey in ch["serves"]:
            rid, nodes = b.room_nodes(f"{storey}/{ch['add_lift']}")
            # The storey's floor, not the room's lowest point: in a stair core that is the top tread of the flight below
            # (2.88 m on Level 2), and a wheeled robot let out there can't take the last riser.
            z = next(s["z"] for s in b.storeys if s["name"] == storey)
            floor = [n for n in nodes if abs(b.xyz[n][2] - z) < 0.1]
            stops.append(max(floor, key=lambda n: b.node_clear[n]))
        x = sum(b.xyz[n][0] for n in stops) / len(stops)
        y = sum(b.xyz[n][1] for n in stops) / len(stops)
        b.add_lift(f"lift in {ch['add_lift']}", stops, x, y)
    return lambda: b.remove_lifts_after(n_lifts, n_edges)


def run_missions(b, sc, defaults, missions, seed=None, solo=False):
    undo = what_if(b, sc)
    try:
        return _run_missions(b, sc, defaults, missions, seed)
    finally:
        undo()


def _run_missions(b, sc, defaults, missions, seed=None):
    sim = Sim(b, sc, defaults, seed)
    for p in sc.get("people", []):
        sim.add_person(p)
    for cls, start, goals, at, dwell in missions:
        sim.add_robot(cls, start, [b.place(g) for g in goals], at, dwell)
    return sim.run().result()


def reach(b, cls, state, sources, goal_doors=frozenset(), back=False):
    """{node: seconds} every node the class reaches from the sources, under a state (goal_doors: front doors it may
    deliver to, as plan's targets); back: every node from which it reaches the sources instead."""
    dist = {s: 0.0 for s in sources}
    heap = [(0.0, s) for s in sources]
    while heap:
        t, n = heapq.heappop(heap)
        if t > dist.get(n, math.inf):
            continue
        for m, k in b.adj[n]:
            if static_block(b, k, cls, goal_doors, m if back else n) or dynamic_block(b, k, cls, state)[0]:
                continue
            nt = t + edge_time(b, k, cls, state)
            if nt < dist.get(m, math.inf):
                dist[m] = nt
                heapq.heappush(heap, (nt, m))
    return dist


def front_doors(b):
    """{flat id: [door id]} from the knowledge graph's elt:frontDoor edges."""
    out = defaultdict(list)
    for e in b.kg["edges"]:
        if e["type"] == "elt:frontDoor":
            out[bare(e["source"])].append(bare(e["target"]))
    return out


def flats_reached(b, cls, state, sources, back=False):
    """{flat id: seconds to its nearest front door} for each flat the class reaches (back: from which it gets back to
    the sources)."""
    got = reach(b, cls, state, sources, frozenset(d for ds in front_doors(b).values() for d in ds), back)
    times = {f: [got[b.door_node[d]] for d in ds if b.door_node.get(d) in got] for f, ds in front_doors(b).items()}
    return {f: min(t) for f, t in times.items() if t}


def baseline(b, sc, defaults):
    """SC01: each class's flats and delivery times with nothing happening, against 05's access graph, directed as both
    are: the flats 06 gets to against 05's reach, those it gets to and back from against its round trip, and those it
    gets to but not back from against its oneWay."""
    graph = access.load(b.case)
    src = [b.approach[d] for d in b.entrances]
    out, mismatches = {}, []
    for c, cls in b.classes.items():
        ours = flats_reached(b, cls, State(), src)
        back = set(flats_reached(b, cls, State(), src, back=True))
        no_lift = State()
        no_lift.lifts_down = {L["name"] for L in b.lifts}
        out[c] = dict(flats=len(flats_reached(b, cls, no_lift, src)), with_lift=len(ours),
                      mean_time=round(sum(ours.values()) / max(len(ours), 1), 1), one_way=graph.results[c]["oneWay"])
        for key, mine in (("reach", set(ours)), ("roundTrip", set(ours) & back), ("oneWay", set(ours) - back)):
            theirs = set(graph.results[c][key])
            if mine != theirs:
                mismatches.append(dict(cls=c, against=key, only_06=sorted(mine - theirs), only_05=sorted(theirs - mine)))
    return dict(classes=out, mismatches=mismatches)


def sweep(b, sc):
    """SC14: close every stair and every entrance in turn; the flats each class loses (single points of failure)."""
    src_all = [b.approach[d] for d in b.entrances]
    base = {c: set(flats_reached(b, cls, State(), src_all)) for c, cls in b.classes.items()}
    out, robust = {}, defaultdict(list)
    stairs = sorted({b.label(bare(n["id"])) for n in b.kg["nodes"] if n["type"] == "elt:Stair"})    # each stair once, by its name
    elements = [("stairs", k) for k in stairs] + [("door", d) for d in b.entrances] + [("lift", L["name"]) for L in b.lifts]
    for kind, ref in elements:
        st = State()
        if kind == "stairs":
            st.closed_stairs.add(ref)
        elif kind == "lift":
            st.lifts_down.add(ref)
        else:
            st.locked_doors.add(ref)
        lost = {}
        for c, cls in b.classes.items():
            got = set(flats_reached(b, cls, st, src_all))
            if base[c]:
                robust[c].append(len(got) / len(base[c]))
            if base[c] - got:
                lost[c] = sorted(base[c] - got)
        if lost:
            out[f"{kind}:{b.label(ref)}"] = lost
    return dict(single_points_of_failure=out,
                robustness={c: round(sum(v) / len(v), 3) for c, v in robust.items() if v},
                elements_tried=len(elements))


def fleet(b, sc, defaults):
    """SC18: one robot per class, N random reachable flats each, over several seeds; hotspots and throughput."""
    f = sc["fleet"]
    src = [b.approach[d] for d in b.entrances]
    rows, hot, traces, hot_rooms, outcomes = [], defaultdict(float), {}, defaultdict(float), {}
    totals = dict(overlaps=0, deadlocks=0, pullovers=0)
    for seed in f["seeds"]:
        rng = random.Random(seed)
        sim = Sim(b, dict(sc, events=[]), defaults, seed)
        for c, cls in b.classes.items():
            flats = sorted(flats_reached(b, cls, State(), src))
            if not flats:
                continue
            goals = [b.door_node[next(d for d in front_doors(b)[x] if d in b.door_node)]
                     for x in rng.sample(flats, min(f["deliveries"], len(flats)))]
            sim.add_robot(c, "outside", goals, rng.uniform(0, 10), dwell=5.0)
        res = sim.run().result()
        traces[seed] = res.pop("trace")
        for r in sim.robots:
            for room, w in r.wait_where.items():
                hot[b.label(room) if room else "doorways and outside (no room)"] += w
                if room:
                    hot_rooms[room] += w
        for k in totals:
            totals[k] += res[k]
        for r in res["robots"]:
            outcomes[r["outcome"]] = outcomes.get(r["outcome"], 0) + 1
            rows.append(dict(seed=seed, cls=r["cls"], delivered=r["delivered"], outcome=r["outcome"], time=res["time"], distance=r["distance"], waits=r["waits"], replans=r["replans"]))
    by = defaultdict(list)
    for r in rows:
        by[r["cls"]].append(r)
    stats = {c: dict(runs=len(v), delivered=sum(x["delivered"] for x in v),
                     mean_wait=round(sum(x["waits"] for x in v) / len(v), 1),
                     mean_distance=round(sum(x["distance"] for x in v) / len(v), 1)) for c, v in by.items()}
    return dict(per_class=stats, totals=totals, hotspots=dict(sorted(hot.items(), key=lambda kv: -kv[1])[:5]), rows=rows,
                hot_rooms={k: round(v, 1) for k, v in hot_rooms.items()}, traces=traces, outcomes=outcomes)


# ---------------------------------------------------------------- judging

def compare(value, rule, ref=None):
    """True/False for a value against '>= 1', '> 0', '<= 1, ...', a number, a bool, or "> SC03's" (ref)."""
    if isinstance(rule, bool):
        return value == rule
    if isinstance(rule, (int, float)):
        return value == rule
    m = re.match(r"\s*([<>]=?)\s*([\d.]+|SC\d+'s)", str(rule))
    if not m:
        return None
    target = ref if "SC" in m[2] else float(m[2])
    if target is None or value is None:
        return None
    return {"<": value < target, "<=": value <= target, ">": value > target, ">=": value >= target}[m[1]]


def expected_outcomes(b, sc, ms):
    """[expected outcome] per robot, in mission order: a mission's own "outcome", or the scenario's "outcomes" by class."""
    by_class = sc.get("outcomes", {})
    flat = {c: v for k, v in by_class.items() for c in classes_in(k)}
    out = []
    lst = sc.get("missions") if isinstance(sc.get("missions"), list) else None
    for i, (cls, *_rest) in enumerate(ms):
        # The scenario's own by-class outcomes first: SC04 reuses SC03's missions, and their outcomes are SC03's.
        out.append(flat.get(cls) or (lst[i].get("outcome") if lst and i < len(lst) else None))
    return out


def judge_outcomes(res, expected):
    """Lines: each robot's outcome against the one expected (the robot's pass or fail, O3 §4)."""
    lines = []
    for r, want in zip(res["robots"], expected):
        got = r["outcome"]
        more = f" (also {', '.join(r['modes'][1:])})" if len(r["modes"]) > 1 else ""
        if want is None:
            lines.append(("note", f"{r['robot']}: {got}{more}; no outcome expected"))
        else:
            lines.append(("ok" if got == want else "WRONG", f"{r['robot']}: {got}{more} (expected {want})"))
    return lines


def judge(sc, res, results):
    """[(ok|WRONG|note, text)] comparing a scenario's result with its expect block."""
    exp, lines = sc.get("expect", {}), []
    robots = res.get("robots", [])
    for key, want in exp.items():
        if key in ("overlaps", "deadlocks", "near_misses", "encounters") and key in res:
            ok = compare(res[key], want if not isinstance(want, str) else want.split(",")[0])
            lines.append(("ok" if ok else "WRONG" if ok is False else "note", f"{key} {res[key]} (expected {want})"))
        elif key == "delivered" and isinstance(want, int) and not isinstance(want, bool):
            n = sum(r["delivered"] for r in robots)
            lines.append(("ok" if n == want else "WRONG", f"delivered {n} (expected {want})"))
        elif key == "lift_waits" and want.startswith("rising"):
            w = [r["lift_wait"] for r in robots]
            ok = all(b > a for a, b in zip(w, w[1:]))
            lines.append(("ok" if ok else "WRONG", f"lift waits {w} (expected rising)"))
        elif key == "waits" and want.startswith("rising"):
            w = [r["waits"] for r in robots]
            ok = all(b > a for a, b in zip(w, w[1:]))
            lines.append(("ok" if ok else "WRONG", f"waits {w} (expected rising)"))
        elif key == "one_waits":
            ok = any(r["waits"] > 0 for r in robots)
            lines.append(("ok" if ok == want else "WRONG", f"waits {[r['waits'] for r in robots]} (expected one to wait)"))
        elif re.fullmatch(r"C\d(\.\.C\d)?", key):
            for c in classes_in(key):
                rs = [r for r in robots if r["cls"] == c]
                if not rs:
                    lines.append(("note", f"{c}: not in the run"))
                    continue
                r = rs[0]
                for field, rule in (want.items() if isinstance(want, dict) else []):
                    if field in ("reason", "note", "route"):
                        if field == "route" and "via core A" in rule:
                            ok = any("core A" in v for v in r["via"]) or r["replans"] > 0
                            lines.append(("ok" if ok else "WRONG", f"{c} route {r['via']} (expected via core A)"))
                        continue
                    if field == "via":
                        ok = rule in r["via"]
                        lines.append(("ok" if ok else "WRONG", f"{c} via {r['via']} (expected {rule})"))
                        continue
                    if field == "arrives_after":
                        ok = r["arrived"] is not None and r["arrived"] >= rule
                        lines.append(("ok" if ok else "WRONG", f"{c} arrived {r['arrived']} s (expected after {rule})"))
                        continue
                    val = r.get(field) if field in r else res.get(field)      # some measures are per scenario
                    if field == "delay" and val is not None:
                        val = val if val > DELAY_TOLERANCE else 0.0
                    ref = None
                    if isinstance(rule, str) and "SC" in rule:
                        other = results.get(re.search(r"SC\d+", rule)[0], {}).get("robots", [])
                        ref = next((x.get(field) for x in other if x["cls"] == c), None)
                    ok = compare(val, rule, ref)
                    lines.append(("ok" if ok else "WRONG" if ok is False else "note", f"{c} {field} {val} (expected {rule})"))
                if r.get("reason"):
                    lines.append(("note", f"{c} reason: {r['reason']}"))
    return lines


def network_defaults():
    """{simulation settings, success: thresholds} from the network framework (00-frameworks/network/network.json)."""
    n = network()
    return {**n["simulation"], "success": n["success"]}


def generic_spec(case):
    """The scenarios any building can run, named by nothing in it (the synthetic building's 20 name its elements):
    G01 reach per class with and without the lift, G02 every stair, entrance and lift closed in turn, G03 a fleet."""
    return dict(case=case, defaults=network_defaults(), scenarios=[
        dict(id="G01", family="baseline", what="every class to every flat it reaches; with and without the lift", expect={}),
        dict(id="G02", family="sweep", what="every stair, entrance and lift closed in turn: single points of failure", expect={}),
        dict(id="G03", family="fleet", what="one robot per class, 5 random reachable flats each, seeds 1-3",
             fleet=dict(per_class=1, deliveries=5, seeds=[1, 2, 3]), outcomes={"all": "PASS"}, expect={})])


def main():
    args = sys.argv[1:]
    if "--case" in args:                       # a real building: the generic scenarios
        i = args.index("--case")
        spec = generic_spec(args[i + 1])
        args = args[:i] + args[i + 2:]
    else:
        spec = dict(load(SCENARIOS), defaults=network_defaults())
    case = spec["case"]
    chosen = set(args)
    b = Building(case)
    b.case = case
    defaults = spec["defaults"]
    if not b.entrances:
        # No way in (02a found no entrance): nothing to simulate. Recorded as the reason the building isn't usable for
        # reach, with every scenario blocked, so the viewer still shows the building and a set can be screened on it.
        out = OUTPUTS / case
        out.mkdir(parents=True, exist_ok=True)
        why = "no entrance in the model (02a): no robot can get in, so the building isn't usable for reach"
        results = {sc["id"]: dict(blocked=why, verdicts=[["blocked", why]]) for sc in spec["scenarios"]}
        (out / "traces.json").write_text("{}")
        (out / "results.json").write_text(json.dumps(dict(case=case, spec=spec, usable_for_reach=False, reason=why,
                                                          ran=time.strftime("%Y-%m-%d %H:%M"), results=results), indent=1))
        print(f"{case}: {why} -> {out / 'results.json'}")
        sys.exit(2)
    out = OUTPUTS / case
    # A run of some scenarios updates the saved results and traces; it doesn't drop the others'.
    old = json.loads((out / "results.json").read_text()) if chosen and (out / "results.json").exists() else {}
    results = old.get("results", {}) if chosen else {}
    traces = json.loads((out / "traces.json").read_text()) if chosen and (out / "traces.json").exists() else {}
    report = []
    t0 = time.time()
    for sc in spec["scenarios"]:
        if chosen and sc["id"] not in chosen:
            continue
        sid = sc["id"]
        if "needs" in sc:
            results[sid] = dict(blocked=sc["needs"], verdicts=[["blocked", sc["needs"]]])
            report.append((sid, sc["what"], [("blocked", sc["needs"])]))
            continue
        try:
            if sc["family"] == "baseline":
                res = baseline(b, sc, defaults)
                per = ", ".join(f"{c}: {v['flats']}" + (f" ({v['with_lift']} with the lift)" if v["with_lift"] != v["flats"] else "")
                                for c, v in res["classes"].items())
                lines = [("ok" if not res["mismatches"] else "WRONG",
                          f"flats per class {per}; differences from 05: {res['mismatches'] or 'none'}")]
            elif sc["family"] == "sweep":
                res = sweep(b, sc)
                lines = []
                for el, want in sc.get("expect", {}).get("single_points_of_failure", {}).items():
                    got = {k: v for k, v in res["single_points_of_failure"].items() if b.label(el.split(":", 1)[1]) in k or el.split(":", 1)[1] in k}
                    lines.append(("ok" if got else "WRONG", f"{el}: {got or 'no flats lost'} (expected {want})"))
                lines.append(("note", f"robustness {res['robustness']}; {len(res['single_points_of_failure'])} of {res['elements_tried']} elements cut off a flat"))
            elif sc["family"] == "fleet":
                res = fleet(b, sc, defaults)
                tot = res["totals"]
                hot = ", ".join(f"{k} {v:.0f} s" for k, v in res["hotspots"].items())
                per = "; ".join(f"{c} {v['delivered']}/{v['runs']} runs complete, wait {v['mean_wait']:.0f} s, {v['mean_distance']:.0f} m"
                                for c, v in res["per_class"].items())
                want = sc.get("outcomes", {}).get("all", "PASS")
                n_all = sum(res["outcomes"].values())
                lines = [("ok" if res["outcomes"].get(want, 0) == n_all else "WRONG",
                          f"outcomes over {n_all} robot runs: {dict(sorted(res['outcomes'].items()))} (expected all {want})"),
                         ("ok" if tot["overlaps"] == 0 else "WRONG",
                          f"overlaps {tot['overlaps']} (expected 0); standoffs {tot['deadlocks']}, pull-overs {tot['pullovers']}"),
                         ("note", f"where robots waited, all seeds: {hot}"),
                         ("note", f"per class: {per}")]
                OUTPUTS.joinpath(case).mkdir(parents=True, exist_ok=True)
                with open(OUTPUTS / case / "fleet.csv", "w", newline="") as fh:
                    w = csv.DictWriter(fh, fieldnames=["seed", "cls", "delivered", "outcome", "time", "distance", "waits", "replans"], extrasaction="ignore")
                    w.writeheader()
                    w.writerows(res.pop("rows"))
                traces[sid] = res.pop("traces")
            else:
                ms = missions_of(b, sc if "same_as" not in sc else {**next(s for s in spec["scenarios"] if s["id"] == sc["same_as"]), **sc})
                base_sc = {**next(s for s in spec["scenarios"] if s["id"] == sc["same_as"]), **sc} if "same_as" in sc else sc
                res = run_missions(b, base_sc, defaults, ms)
                traces[sid] = res.pop("trace")
                lines = judge_outcomes(res, expected_outcomes(b, base_sc, ms)) + judge(sc, res, results)
        except ValueError as e:                      # a scenario naming something the building doesn't have
            res, lines = dict(error=str(e)), [("WRONG", str(e))]
        res["verdicts"] = [[st, tx] for st, tx in lines]
        results[sid] = res
        report.append((sid, sc["what"], lines))
        print(f"{sid}  {sc['what']}")
        for status, text in lines:
            print(f"   {status:7} {text}")
    out.mkdir(parents=True, exist_ok=True)
    (out / "traces.json").write_text(json.dumps(traces, separators=(",", ":")))
    (out / "results.json").write_text(json.dumps(dict(case=case, spec=spec, ran=time.strftime("%Y-%m-%d %H:%M"),
                                                                 seconds=round(time.time() - t0, 1), results=results), indent=1, default=str))
    flat = [s for _, _, ls in report for s, _ in ls]
    print(f"\n{flat.count('ok')} ok, {flat.count('WRONG')} wrong, {flat.count('blocked')} blocked, "
          f"{flat.count('note')} notes in {time.time() - t0:.0f} s -> {OUTPUTS / case / 'results.json'}")


def load(path):
    if not Path(path).exists():
        sys.exit(f"{path} not found: run the step that writes it first (see README.md)")
    return json.loads(Path(path).read_text())


if __name__ == "__main__":
    main()
