"""Step 06: deliveries. Every robot class to every front door, alone and then under each disruption (O4's B and C).

The runs a certificate rates. 07 reads them and judges; it runs no robot:

    05's access graph (which front doors a class gets to and back from) + 04d's class network + 03's stairs
        │
        ├─ B   one robot, alone, nothing going wrong, from the street to the door and back, if the access graph
        │      has the round trip (there and back, each way across judged as 05 judges it); each leg judged apart (there: to the hand-over, back: to the street)
        └─ C   the same delivery, one disruption at a time: D1 each door, stair and entrance on its route closed,
               N2 its lift out, N3 a person in its narrowest stretch, N4 a robot of its class coming the other way,
               N5 the last corridor door closed for 60 s
        ▼
    deliveries.json (per class x front door: B, the route, C) and delivery-runs.json (every run's trace, for the
    view platform's Simulation tab)

N1 and N2 remove an element: the access graph says whether the door is still reached (else NO_ROUTE), the planner
how long the way round takes (LATE, WASTED). N3–N5 involve other bodies or time, so they run in the simulation. The
settings and success thresholds are the network framework's (00-frameworks/network/network.json).

Every class runs, also one with no way in: its deliveries are NO_ROUTE, and 07's gate decides what that means.

    python deliveries.py                        # the synthetic building
    python deliveries.py "Building B"   # any case with an access graph (05)
"""

import json
import math
import sys
import time
from collections import defaultdict

import networkx as nx

import dynamics as dyn
from dynamics import access, bare

DEFAULT_CASE = "SYN - Synthetic Building"
STAND_S = 60.0          # s the corridor door stays closed (N5)
END_GAP = 2.0           # m: N3 and N4 meet at the narrowest point at least this far from either end of the route


# ---------------------------------------------------------------- the access graph per class

def fronts_reached(g4, c, drop=frozenset(), force=frozenset()):
    """{front door} type c reaches from the street on 05's access graph, with the nodes in drop taken out and the
    failing nodes and approach arcs in force made usable."""
    return {x for x in access.reached(g4, access.usable(g4, c, drop, force)) if g4.g.nodes[x]["type"] == "front"}


def fronts_round_trip(g4, c, drop=frozenset()):
    """{front door} type c gets to from the street and back on 05's access graph, with the nodes in drop taken out:
    the doors 06 may deliver to (user, 2026-12-18: if access can't pass, the simulation fails). Reach alone let 06 run
    a delivery 05 sees no way back from (Building A, C4: back through D1013 from R184, one-sided D2)."""
    h = access.usable(g4, c, drop)
    if "site" not in h:
        return set()
    flats = set(g4.zones("flat"))
    there = {access.results.base(k) for k in access.results.search(h, "site", flats)}
    back = {access.results.base(k) for k in access.results.search(h, "site", flats, reverse=True)}
    return {x for x in there & back if g4.g.nodes[x]["type"] == "front"}


def blocking(b, g4, c, front, src=(), goal=None):
    """["element: cause"] that close the round trip to this front door for type c, first cause first: 05's own
    fewestFixes for its flat (the fewest failing nodes and arcs on a way there and back), then 05's verdicts on the
    way 06's planner would drive there and back without them (04d's network only: what 06 did before 2026-12-18),
    then what blocks 05's fewest-steps ways there and back, whatever a type can use. An approach arc is named with the
    space it is entered from: one-sided."""
    g, flats = g4.g, set(g4.zones("flat"))
    there = access.direct(g4, front)
    try:
        back = nx.shortest_path(g.subgraph(set(g) - flats), front, "site")
    except nx.NetworkXNoPath:
        back = []
    fixes = (g4.results.get(c, {}).get("fewestFixes") or {}).get(g.nodes[front]["flat"]) or []
    found = [(x, access.cause((g.edges[x.split(">", 1)] if ">" in x else g.nodes[x])["use"][c]), "05's fewest fixes")
             for x in fixes]
    out = [f"{b.label(x.rpartition('>')[2])}{f' entered from {b.label(x.rpartition(chr(62))[0])}' if '>' in x else ''}: "
           f"{why} ({where})" for x, why, where in found]
    if goal is not None and src:
        out += [f"{why} (06's way {leg})" for leg, why in planner_blocks(b, c, src, goal)]
    for leg, way in (("there", there), ("back", back)):
        for x, why in access.blocked(g4, c, way):
            z, _, e = x.rpartition(">")
            out.append(f"{b.label(e)}{f' entered from {b.label(z)}' if z else ''}: {why} ({leg})")
    seen = []
    for o in out:                                    # one line per element and cause, the first found
        if not any(s.rsplit(" (", 1)[0] == o.rsplit(" (", 1)[0] for s in seen):
            seen.append(o)
    return seen


def planner_blocks(b, c, src, goal):
    """[(leg, cause)]: 05's verdicts on the links 06's planner takes there and back with 05 left out."""
    cls, keep = b.classes[c], b.access_block.get(c)
    b.access_block[c] = {}
    try:
        there, _ = dyn.plan(b, cls, dyn.State(), src, [goal])
        back, _ = dyn.plan(b, cls, dyn.State(), [goal], src)
    finally:
        b.access_block[c] = keep
    out = []
    for leg, path in (("there", there), ("back", back)):
        for u, v in zip(path or [], (path or [])[1:]):
            k = link(b, u, v)
            hit = keep.get((k, None)) or keep.get((k, u))
            if hit and hit[0] != b.node_door.get(goal) and (leg, hit[1]) not in out:
                out.append((leg, hit[1].replace(" (access graph)", "")))
    return out


def link(b, a, c):
    return next(k for m, k in b.adj[a] if m == c)


def on_route(b, path, stair_ref):
    """(doors, stairs as refs, rooms, lifts) a path passes, in order."""
    doors, stairs, rooms, lifts = [], [], [], []
    for a, c in zip(path, path[1:]):
        k = link(b, a, c)
        e = b.edges[k]
        if e["door"] and e["door"] not in doors:
            doors.append(e["door"])
        if e["kind"] == "lift":
            name = b.lifts[e["lift"]]["name"]
            if name not in lifts:
                lifts.append(name)
        for ref in stair_ref.get(b.stair_of.get(k), []):
            if ref not in stairs:
                stairs.append(ref)
    for n in path:
        if b.room[n] is not None and b.room[n] not in rooms:
            rooms.append(b.room[n])
    return doors, stairs, rooms, lifts


def times_along(b, cls, path):
    """[seconds from the start to each node of the path] by 06's link times."""
    t = [0.0]
    for a, c in zip(path, path[1:]):
        t.append(t[-1] + dyn.edge_time(b, link(b, a, c), cls, dyn.State()))
    return t


def meet(path, t, t_other, i):
    """(start node, start time) for someone going the other way, from the front door end, to be at path[i] when the
    robot is (t: the robot's times along the path, t_other: theirs). From the door itself, late, if that is far enough;
    else from the point along the route that far from path[i]."""
    back = t_other[-1] - t_other[i]
    if back <= t[i]:
        return path[-1], t[i] - back
    j = next(j for j in range(i, len(path)) if t_other[j] - t_other[i] >= t[i])
    return path[j], 0.0


def length(b, path):
    return sum(math.dist(b.xyz[a], b.xyz[c]) for a, c in zip(path, path[1:]))


# ---------------------------------------------------------------- runs

def person_body(defaults):
    """A person walking: climbs stairs, opens doors, and takes the stairs, not the lift. The simulator boards robots onto
    a car (its lift calls); a person routed through a lift stood at its door for good, and on 5869 a robot coming
    back for the same lift waited behind them to the time limit (2026-11-30)."""
    return dict(width=defaults["people"]["width"], depth=0.4, speed=defaults["people"]["speed"], climbs_stairs=True,
                max_riser=9.0, max_step=9.0, door_access="manual", lift_access="none")


def simulate(b, defaults, c, goals, events=(), person=None, other=None):
    """06's result rows for one robot of class c from the street to the goals; with a person walking (their route of
    nodes, start time), or another robot of the class (start node, goal node, start time)."""
    sim = dyn.Sim(b, dict(events=list(events)), defaults)
    if person:
        route, at = person
        p = dyn.Agent("person", person_body(sim.d), b, route[0], person=True)
        p.sources, p.goals, p.start_at, p.leave_at, p.route = [route[0]], [route[-1]], at, math.inf, route
        sim.people.append(p)
    r = sim.add_robot(c, "outside", goals)
    # There and back (user, 2026-11-30: paths are two-way, and Events shows the robot coming back): after the delivery
    # the robot returns to the street it set off from, through whatever the disruption left.
    r.goals.append(r.sources[0])
    r.returns = True
    if other:
        start, goal, at = other
        r = sim.add_robot(c, "outside", [goal], start_at=at)
        r.sources, r.node, r.path, r.travelled_nodes = [start], start, [start], [start]
    return sim.run().result()


# ---------------------------------------------------------------- runs for the viewer
# Every run is kept as the viewer plays a scenario (the view platform): its trace, the events it drew, its verdict.

def path_trace(b, c, path, note):
    """A trace of one robot driving a planned path (N1, N2: judged on the planner, so drawn, not simulated)."""
    cls = b.classes[c]
    t = times_along(b, cls, path)
    frames, k, T = [], 0, t[-1]
    stamps = [i * dyn.TRACE_STEP for i in range(int(T / dyn.TRACE_STEP) + 1)] + [T]
    for ts in stamps:
        while k < len(t) - 2 and t[k + 1] < ts:
            k += 1
        a, z = b.xyz[path[k]], b.xyz[path[min(k + 1, len(path) - 1)]]
        f = min(max((ts - t[k]) / ((t[k + 1] - t[k]) if k + 1 < len(t) and t[k + 1] > t[k] else 1.0), 0.0), 1.0)
        p = [a[j] + f * (z[j] - a[j]) for j in range(3)]
        frames.append([round(ts, 1), [[round(p[0], 2), round(p[1], 2), round(p[2], 2),
                                       dyn.Sim.STATES.index("done" if ts >= T else "moving")]]])
    return dict(states=dyn.Sim.STATES, frames=frames, log=[[0.0, note], [round(T, 1), f"{c}#1 delivers"]],
                agents=[dict(name=f"{c}#1", cls=c, person=False, width=cls["width"], depth=cls.get("depth", cls["width"]))])


def stopped_trace(b, c, node, why):
    """A robot that never sets off (no route): at the street, failed, so the closed element is drawn beside it."""
    cls = b.classes[c]
    x, y, z = (round(v, 2) for v in b.xyz[node])
    fr = [[x, y, z, dyn.Sim.STATES.index("failed")]]
    return dict(states=dyn.Sim.STATES, frames=[[0.0, fr], [2.0, fr]], log=[[0.0, f"{c}#1: no route: {why}"]],
                agents=[dict(name=f"{c}#1", cls=c, person=False, width=cls["width"], depth=cls.get("depth", cls["width"]))])


def add_run(ctx, d, test, what, result, detail, trace, events=()):
    """Keep one run; its id is the delivery's (class-flat-door) plus the test."""
    rid = f"{d['cls']}-{d['flat']}-{d['door']}-{test}"
    d.setdefault("runs", []).append(rid)
    ctx["runs"].append(dict(id=rid, what=f"{d['cls']} to {d['door_name']} ({d['flat']}): {what}",
                            family=test.split(".")[0], cls=d["cls"], result=result, trace=trace, events=list(events),
                            verdicts=[["ok" if result == "PASS" else "WRONG", f"{result}" + (f": {detail}" if detail else "")]]))
    return rid


def ev_door(b, d, state, t=0.0):
    return dict(t=t, state=state, kind="door", doors=[d], label=b.label(d))


OBSTACLE = (0.6, 0.4)    # m: a cart, a pair of bins, a stack of parcels: the size O3 B8 names, set across the route


OBSTACLE_DOOR_GAP = 1.0  # m: a cart stands at least this far along the route from where it enters or leaves a room,
                         # not in a doorway


def obstacle_spots(b, path, goal):
    """[(node, storey name)]: where N6 puts a cart, one per common room the route crosses before the destination's own
    (corridors, lobbies, not the flat): the middle of the route's stretch through that room (user, 2026-11-30: the
    narrowest point sat by a doorway or a nook, off the way), at least OBSTACLE_DOOR_GAP from its doorways. N7 puts
    them all at once."""
    dest = b.room[goal]
    storeys = b.storeys                               # the v5 graph's bot:Storey nodes, {name, z} (was type "storey")
    if not storeys:
        return []
    t = [0.0]
    for a, c in zip(path, path[1:]):
        t.append(t[-1] + math.dist(b.xyz[a], b.xyz[c]))
    stretches = []                                    # [(room, [path index])], in route order
    for i, n in enumerate(path):
        r = b.room[n]
        if r is None or r == dest:
            continue
        if stretches and stretches[-1][0] == r and stretches[-1][1][-1] == i - 1:
            stretches[-1][1].append(i)
        else:
            stretches.append((r, [i]))
    spots, seen = [], set()
    for r, idx in stretches:
        if r in seen:
            continue
        inner = [i for i in idx if t[i] - t[idx[0]] >= OBSTACLE_DOOR_GAP and t[idx[-1]] - t[i] >= OBSTACLE_DOOR_GAP]
        if not inner:
            continue
        seen.add(r)
        mid = (t[idx[0]] + t[idx[-1]]) / 2
        n = path[min(inner, key=lambda i: abs(t[i] - mid))]
        st = min(storeys, key=lambda s: abs(s["z"] - b.xyz[n][2]))
        spots.append((n, st["name"]))
    return spots


def obstacle_box(b, n):
    """[x0, y0, x1, y1]: the cart at node n, on the route's centre line (user, 2026-11-30): the robot passes on
    either side or not at all. Against the wall (2026-11-30, earlier) it left the line clear and tested little; centred,
    a 1.1 m corridor (5869) leaves ~0.25 m a side, which is the finding: a cart there blocks it."""
    x, y = b.xyz[n][0], b.xyz[n][1]
    return [round(x - OBSTACLE[0] / 2, 2), round(y - OBSTACLE[1] / 2, 2), round(x + OBSTACLE[0] / 2, 2), round(y + OBSTACLE[1] / 2, 2)]


def late(success, solo, t):
    return t > success["late_factor"] * solo and t - solo > success["late_grace"]


# ---------------------------------------------------------------- one delivery

def legs(result, why, row=None):
    """{there, back}: B's run split at the hand-over. A leg not finished takes the run's result; back's seconds and
    metres run from the hand-over."""
    r = row or {}
    arrived, returned, there_m = r.get("arrived"), r.get("returned"), r.get("there_m")
    there = dict(result="PASS" if arrived is not None else result, seconds=arrived, metres=there_m)
    back = dict(result="PASS" if returned is not None else result,
                seconds=round(returned - arrived, 1) if returned is not None else None,
                metres=round(r["distance"] - there_m, 1) if there_m is not None else None,
                why=None if returned is not None else why)
    return dict(there=there, back=back)


def deliver(b, ctx, c, flat, front):
    """One delivery: {flat, door, door_name, cls, B, runs}, and when the robot sets off the route, the elements it
    passes (refs, for 07's evidence) and, when B passes, C."""
    cls = b.classes[c]
    g4 = ctx["access"]
    src = [b.approach[d] for d in b.entrances]
    goal = b.door_node.get(front)
    d = dict(flat=flat, door=front, door_name=b.label(front), cls=c)

    path, solo = dyn.plan(b, cls, dyn.State(), src, [goal]) if goal is not None and front in ctx["round"][c] else (None, None)
    if path is None:
        blocked = blocking(b, g4, c, front, src, goal) if front not in ctx["round"][c] else []
        why = "; ".join(blocked) or ("no door node on the navigation graph" if goal is None
                                     else dyn.why_not(b, cls, dyn.State(), src, [goal]))
        d["B"] = dict(result="NO_ROUTE", why=why, **legs("NO_ROUTE", why))
        add_run(ctx, d, "B", "alone, undisturbed, there and back", "NO_ROUTE", why, stopped_trace(b, c, src[0], why))
        return d
    res = simulate(b, ctx["defaults"], c, [goal])
    row = res["robots"][0]
    doors, stairs, rooms, lifts = on_route(b, path, ctx["stair_ref"])
    # Narrowest point inside, at least END_GAP m from either end: at the end the meeting is in the doorway, where
    # whoever comes the other way is walking to the robot's own spot (N3 ran 600 s of pull-overs, 2026-11-29).
    along = [0.0]
    for a_, c_ in zip(path, path[1:]):
        along.append(along[-1] + math.dist(b.xyz[a_], b.xyz[c_]))
    inner = [n for j, n in enumerate(path) if b.room[n] is not None and END_GAP <= along[j] <= along[-1] - END_GAP]
    narrow = min(inner, key=lambda n: b.node_clear[n]) if inner else None
    d["route"] = dict(seconds=round(solo, 1), metres=round(length(b, path), 1),
                      doors=[b.label(x) for x in doors], stairs=[b.label(s) for s in stairs], lifts=lifts,
                      narrowest=round(2 * b.node_clear[narrow], 2) if narrow is not None else None,
                      entrance=next((b.label(x) for x in doors if x in b.entrances), None))
    d["elements"] = doors + stairs + rooms
    if not row["delivered"]:
        mode = row["outcome"].split(":", 1)[1] if ":" in row["outcome"] else "TIMEOUT"
        result = mode if mode in ("NO_ROUTE", "NO_TURN", "TIMEOUT") else "TIMEOUT"
        d["B"] = dict(result=result, why=row["reason"], **legs(result, row["reason"], row))
        add_run(ctx, d, "B", "alone, undisturbed, there and back", d["B"]["result"], row["reason"], res["trace"])
        return d
    d["B"] = dict(result="PASS", **legs("PASS", None, row))
    add_run(ctx, d, "B", "alone, undisturbed, there and back", "PASS",
            f"{solo:.0f} s there, {length(b, path):.0f} m; via {', '.join(d['route']['doors'])}", res["trace"])
    d["C"] = disrupt(b, ctx, d, c, cls, path, solo, goal, front, doors, stairs, lifts, narrow, src)
    return d


def disrupt(b, ctx, cell, c, cls, path, solo, goal, front, doors, stairs, lifts, narrow, src):
    """{tests: [{id, what, result}], survived, applicable}: each disruption that applies to this delivery's route
    (b.adj is already the class's network)."""
    defaults = ctx["defaults"]
    tests = []

    def by_plan(did, what, st, events, element):
        open_ = front in fronts_round_trip(ctx["access"], c, drop={element} - {None})
        p, t = dyn.plan(b, cls, st, src, [goal]) if open_ else (None, None)
        if p is None:
            res = "NO_ROUTE"
        elif late(defaults["success"], solo, t):
            res = "LATE"
        elif length(b, p) - length(b, path) > defaults["success"]["max_wasted"]:
            res = "WASTED"
        else:
            res = "PASS"
        tests.append(dict(id=did, what=what, result=res, seconds=round(t, 1) if t else None))
        detail = (f"{t:.0f} s against {solo:.0f} s undisturbed, {length(b, p):.0f} m against {length(b, path):.0f} m"
                  if p else "no other route")
        trace = path_trace(b, c, p + p[-2::-1], f"{what}: 06's planner takes the way round and back (no run)") if p else \
            stopped_trace(b, c, src[0], f"{what}, and no other way")
        add_run(ctx, cell, f"{did}.{len(tests)}", what, res, detail, trace, events)

    for d in doors:                                                  # N1: each door and entrance on the route
        if d == front:
            continue
        st = dyn.State()
        st.locked_doors.add(d)
        by_plan("N1", f"{'entrance' if d in b.entrances else 'door'} {b.label(d)} closed", st, [ev_door(b, d, "locked")], d)
    for ref in stairs:
        s = b.label(ref)
        st = dyn.State()
        st.closed_stairs.add(s)
        by_plan("N1", f"stair {s} closed", st, [dict(t=0.0, state="closed", kind="stairs", stairs=[s], label=f"stairs {s}")], ref)
    for L in lifts:                                                  # N2: its lift out
        st = dyn.State()
        st.lifts_down.add(L)
        by_plan("N2", f"{L} out of service", st, [dict(t=0.0, state="out of service", kind="lift", lifts=[L], label=L)], None)

    def by_run(did, what, res, both=False, events=()):
        rows = res["robots"]
        rs = rows[:2] if both else rows[:1]
        bad = [r["outcome"].split(":", 1)[1] for r in rs if r["outcome"] != "PASS"]
        tests.append(dict(id=did, what=what, result=bad[0] if bad else "PASS",
                          seconds=rows[0]["arrived"], waits=rows[0]["waits"]))
        r0 = rows[0]
        detail = (f"arrived {r0['arrived']} s against {solo:.0f} s undisturbed, waited {r0['waits']:.0f} s"
                  if r0["delivered"] else r0.get("reason") or "")
        add_run(ctx, cell, f"{did}.{len(tests)}", what, tests[-1]["result"], detail, res["trace"], events)

    if narrow is not None:
        w = f"{2 * b.node_clear[narrow]:.2f} m in {b.label(b.room[narrow])}"
        t = times_along(b, cls, path)
        i = path.index(narrow)
        person = dict(person_body(defaults))
        tp = times_along(b, person, path)
        # Whoever comes the other way walks on out of the building, by the entrance the robot came in by, and leaves
        # at its street point. "Away" was any node with no room about 6 m from there, but on Building A 1,032 nodes have
        # no room, stairs and cores on every level, and the person left at the foot of a stair inside (2026-12-07).
        away = path[0]
        pstart, pat = meet(path, t, tp, i)
        # The person walks the robot's route back, as it is, not one planned for their body: planned, no one left
        # Building A (2026-12-07). Its entrance is 0.62 m and R66 0.48 m, under a person's 0.70 m (their 0.60 m and
        # the robots' margin), so the plan failed and they vanished where they set off, or left at the old "away".
        route = path[:path.index(pstart) + 1][::-1]
        by_run("N3", f"a person walking the other way, met where the route is narrowest ({w})",
               simulate(b, defaults, c, [goal], person=(route, pat)))
        start, at = meet(path, t, t, i)
        by_run("N4", f"a {c} coming the other way, met where the route is narrowest ({w})",
               simulate(b, defaults, c, [goal], other=(start, away, at)), both=True)
    corridor = [d for d in doors if d != front and d not in b.entrances]
    if corridor:                                                     # N5: the last corridor door, closed 60 s
        d = corridor[-1]
        ev = [dict(t=0.0, element=f"door:{d}", state="closed"), dict(t=STAND_S, element=f"door:{d}", state="open")]
        by_run("N5", f"door {b.label(d)} closed for {STAND_S:.0f} s", simulate(b, defaults, c, [goal], events=ev),
               events=[ev_door(b, d, "closed"), ev_door(b, d, "open", STAND_S)])
    carts = [(n, storey, obstacle_box(b, n)) for n, storey in obstacle_spots(b, path, goal)]
    size = f"{OBSTACLE[0]} x {OBSTACLE[1]} m, a cart or bins"
    shown = lambda cs: [dict(t=0.0, kind="obstacle", box=box, storey=st, label="obstacle", state="placed") for _, st, box in cs]
    run = lambda cs: simulate(b, defaults, c, [goal], events=[dict(t=0.0, obstacle=dict(storey=st, box=box)) for _, st, box in cs])
    for cart in carts:                                               # N6: one obstacle, in each common room in turn
        by_run("N6", f"an obstacle ({size}) in the middle of {b.label(b.room[cart[0]])}", run([cart]), events=shown([cart]))
    if len(carts) > 1:                                               # N7: all of them at once (one is N6 already)
        by_run("N7", f"{len(carts)} obstacles ({size}), one in each of {', '.join(b.label(b.room[n]) for n, _, _ in carts)}",
               run(carts), events=shown(carts))
    return dict(tests=tests, survived=sum(x["result"] == "PASS" for x in tests), applicable=len(tests))


# ---------------------------------------------------------------- main

def deliveries(case):
    """({case, ran, deliveries: [delivery]}, [run]) for every class x front door of the case."""
    b = dyn.Building(case)
    b.case = case
    stair_ref = defaultdict(list)
    for n in b.kg["nodes"]:
        if n["type"] == "elt:Stair":
            stair_ref[b.label(bare(n["id"]))].append(bare(n["id"]))
    g4 = access.load(case)
    fronts = access.fronts(g4)
    ctx = dict(access=g4, stair_ref=stair_ref, defaults=dyn.network_defaults(), runs=[],
               round={c: fronts_round_trip(g4, c) for c in b.classes})
    out = dict(case=case, ran=time.strftime("%Y-%m-%d %H:%M"), deliveries=[])
    if not b.entrances:
        out["why"] = "no entrance in the model (02a): no class has a way in"
        return out, []
    t0 = time.time()
    for i, c in enumerate(b.classes, 1):
        for f in fronts:
            out["deliveries"].append(deliver(b, ctx, c, f["flat"], f["door"]))
        print(f"[{i}/{len(b.classes)}] {c}: {len(fronts)} front doors ({time.time() - t0:.0f} s)")
    out["seconds"] = round(time.time() - t0, 1)
    return out, ctx["runs"]


def main():
    case = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_CASE
    o, runs = deliveries(case)
    out = dyn.OUTPUTS / case
    out.mkdir(parents=True, exist_ok=True)
    (out / "deliveries.json").write_text(json.dumps(o, indent=1, default=str))
    # The runs as the viewer plays them: written with the deliveries, so the two never disagree.
    (out / "delivery-runs.json").write_text(json.dumps(runs, separators=(",", ":"), default=str))
    ok = sum(d["B"]["result"] == "PASS" for d in o["deliveries"])
    print(f"{case}: {ok}/{len(o['deliveries'])} delivered alone, {len(runs)} runs -> {out / 'deliveries.json'}")


if __name__ == "__main__":
    main()
