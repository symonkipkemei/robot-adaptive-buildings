"""04d step 2, passage: whether the building's own checks close a link to a class (O2, through 03's knowledge graph).

A link a class's body fits (step 1) is still unusable if an element it passes fails one of PASSAGE for the class: the
door it passes (04c's door field), the stair its flight belongs to, or the room at either end (04b). 02d measures each
element against each class; 03's v5 knowledge graph carries the verdicts as rr:Check nodes. A front door's DOORSTEP
failures (room to wait in front of it) are kept apart: they apply only when that door is the destination.

    stairs_of(g, kg) -> {link: stair ref} for every stair link
    failures(kg, features) -> {element or space: {class: [(feature, value, expected, side)]}}
    passage_failure(link, k, cls, stair_of, room, passage, frm) -> (element, (feature, value, expected, side)), or None
"""

import math
from collections import defaultdict

STAIR_REACH = 0.05       # m: a stair link belongs to a stair whose storeys bracket its middle, within this


def bare(kg_id):
    return kg_id.split("/", 1)[1] if "/" in kg_id else kg_id


def stairs_of(g, kg):
    """{link: stair ref} for every stair link: the flight 04c wrote on its tread or landing end (the node's group), or,
    for a link with neither, the knowledge graph's stair whose storeys bracket it, nearest in plan. The group comes
    first: by plan alone the top link of Building A's step flight #502 went to #505, whose foot is nearer."""
    group = g["node_fields"].index("group")
    stair_ids = {bare(n["id"]) for n in kg["nodes"] if n["type"] == "elt:Stair"}
    node = {n["id"]: n for n in kg["nodes"]}
    ends = defaultdict(dict)
    for e in kg["edges"]:
        if e["type"] in ("elt:lowerStorey", "elt:upperStorey"):
            ends[e["source"]][e["type"]] = node[e["target"]]["floorLevel"]
    spans = []
    for sid, z in ends.items():
        n, low, high = node[sid], z["elt:lowerStorey"], z["elt:upperStorey"]
        top = high if high > low else low + n["totalRise"]
        spans.append((low - STAIR_REACH, top + STAIR_REACH, (n["x"], n["y"]), bare(sid)))
    out = {}
    for k, (a, b, *_rest) in enumerate(g["edges"]):
        if g["edges"][k][3] != "stair":
            continue
        flight = next((f"#{g['nodes'][n][group]}" for n in (a, b) if f"#{g['nodes'][n][group] or ''}" in stair_ids), None)
        if flight:
            out[k] = flight
            continue
        (xa, ya, za), (xb, yb, zb) = g["nodes"][a][:3], g["nodes"][b][:3]
        zm, xm, ym = (za + zb) / 2, (xa + xb) / 2, (ya + yb) / 2
        fits = [(math.hypot(xm - s[2][0], ym - s[2][1]), s[3]) for s in spans if s[0] <= zm <= s[1]]
        if fits:
            out[k] = min(fits)[1]
    return out


def failures(kg, features):
    """{element or space: {class: [(feature, value, expected, side)]}} for the features failed, from the knowledge
    graph's rr:Check nodes; side is the room a directional check is approached from (rr:approachedFrom), else None."""
    node = {n["id"]: n for n in kg["nodes"]}
    check = defaultdict(dict)
    for e in kg["edges"]:
        if e["type"] in ("rr:feature", "rr:robotType", "rr:element", "rr:space", "rr:approachedFrom"):
            check[e["source"]][e["type"]] = bare(e["target"])
    out = defaultdict(lambda: defaultdict(list))
    for cid, c in check.items():
        n, f = node[cid], c["rr:feature"]
        if n["verdict"] != "Fail" or f not in features:
            continue
        val = n.get("value")
        fail = (f, round(val, 3) if isinstance(val, float) else val, n.get("expected"), c.get("rr:approachedFrom"))
        on = out[c.get("rr:element") or c["rr:space"]][c["rr:robotType"]]
        if fail not in on:
            on.append(fail)
    return out


def passage_failure(e, k, cls, stair_of, room, passage, frm=None):
    """The first failure that closes link e (index k) to class cls: its door, its stair, then the rooms at its ends.
    frm: the end node the link is crossed from. A directional failure counts only when that node's room is its side,
    so it falls on the link that enters the doorway from that room; frm None counts every side.
    Returns (element, (feature, value, expected, side)), or None."""
    elements = [x for x in (e[6], stair_of.get(k), room[e[0]], room[e[1]]) if x]
    return next(((el, f) for el in elements for f in passage.get(el, {}).get(cls, [])
                 if frm is None or f[3] in (None, room[frm])), None)
