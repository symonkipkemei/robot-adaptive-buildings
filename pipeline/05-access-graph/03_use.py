"""05 step 3, use: per robot type, a use on every space node, element node and approach arc (definition §4).

    space node      its passage checks (rr:space): the floor, P1 width, M2 slope, D3 vestibule
    element node    its non-directional passage checks (rr:element), and the type's capabilities from 00:
                    a stair fails a type that doesn't climb; a lift fails a type with no lift access
    approach arc    the element's directional passage checks approached from the arc's tail (rr:approachedFrom)
    front element   nothing: a front door is the destination, the robot doesn't go through it (11-29)
    leave arc, site, flat   always usable; no use is written

A check counts when its feature's role in the catalogue is passage; flag checks never count. On the approach arc to
a door that is not a front door, a doorstep check counts too: doorstep features (D2 clear floor, E4) are the room to
stand at a door, and 03 judges D2 once per side, so the side a robot comes from needs it to pass. Provisional answer
to pending decision 1 (definition §9), 2026-12-15: drop "doorstep" from APPROACH_COUNTS to undo it.

    use = {ok, okCertain, cause: [{feature, verdict} | {capability}], assumed: [feature]}

Unknown is counted twice: a pass for ok, a fail for okCertain.

    add(build)
"""

from importlib import import_module

zone_node = import_module("01_zones").zone_node

COUNTED = {"passage"}            # catalogue roles that can close a node or arc
APPROACH_COUNTS = {"passage", "doorstep"}   # roles that close an approach arc to a door that isn't a front door
FRONT_COUNTS = set()             # a front door counts nothing (11-29); pending decision 2 may add {"doorstep"}


def add(b):
    i, g = b.inputs, b.g
    for x, d in g.nodes(data=True):
        if d["type"] == "space":
            d["use"] = {t: judge(i, d["ref"], t, COUNTED, side=None) for t in b.types}
        elif d["layer"] == "element":
            counts = FRONT_COUNTS if d["type"] == "front" else COUNTED
            d["use"] = {t: judge(i, d["ref"], t, counts, side=None, kind=d["type"]) for t in b.types}
    for u, v, a in g.edges(data=True):
        if a["role"] == "approach":
            counts = FRONT_COUNTS if g.nodes[v]["type"] == "front" else APPROACH_COUNTS
            a["use"] = {t: judge(i, g.nodes[v]["ref"], t, counts, side=u) for t in b.types}


def judge(i, on, t, counts, side, kind=None):
    """{ok, okCertain, cause, assumed} for knowledge-graph element or space `on` and robot type t.

    side None: the non-directional checks (and capabilities for kind). side a zone node: the directional checks
    approached from that zone."""
    cause, assumed = [], []
    for feature, typ, verdict, frm in i.checks.get(on, []):
        if typ != t or i.roles.get(feature) not in counts:
            continue
        if side is None and frm is not None:
            continue                                     # a side's check: counted on that side's approach arc
        if side is not None and (frm is None or zone_node(i, frm) != side):
            continue
        if verdict == "Fail":
            cause.append(dict(feature=feature, verdict="Fail"))
        elif verdict == "Unknown":
            assumed.append(feature)
    rt = i.robot_types[t]
    if kind == "stair" and not rt["climbs_stairs"]:
        cause.append(dict(capability="climbsStairs"))
    if kind == "lift" and rt.get("lift_access", "none") == "none":
        cause.append(dict(capability="liftAccess"))
    return dict(ok=not cause, okCertain=not cause and not assumed, cause=cause, assumed=sorted(set(assumed)))
