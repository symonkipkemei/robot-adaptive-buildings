"""Stairs, classified from their geometry, tread by tread (user, 2026-11-15): runs, the landings between them, the turn
each landing carries, winders, and a type that follows from them, not from the model's label.

A stair's **levels** are the upward faces of its flights and of its LANDING slabs, grouped by height: each is a tread
or a platform. A **platform** is a level much larger than the stair's typical tread; platforms within a step's height
of each other are one **landing**, and a landing on more than one level is a **stepped landing** (Building A's #506:
0.91 m and 1.10 m, a 0.19 m step part-way across). A **run** is the treads between landings; its direction is from its
first tread to its last, in plan. A **turn** is the angle between the runs either side of a landing. A tread that isn't
a rectangle (front and back edges not parallel) is a **winder**.

Each run's **risers** (user, 2026-11-15: no IFC property records them, Revit's riser setting isn't exported, and
names don't say): between two consecutive treads, the vertical faces facing down the stair, between the two treads
in plan and in height, cover the gap (rise × tread width). A riser covered 70% or more is **closed**; less is
**open**: only the tread's own thickness (a 5 cm tread over a 19 cm rise covers about a quarter). Under 10%, no face
was found at all, not even a tread's edge: the riser isn't read (None), not open. A run is closed, open or mixed; a
stair the same, from its runs; None where none was read.

    type   straight run   no turn (a landing between two runs going the same way included)
           quarter-turn   a turn of about 90° on a landing
           half-turn      a turn of about 180° on a landing (a return or dog-leg stair)
           winding        winders: the turn is made on wedge-shaped treads, not a landing
           spiral         the model says SPIRAL_STAIR

A robot turns round a landing's **inner corner** (user, 2026-11-15: a U for a half-turn, an L for a quarter-turn, not
a spin on the spot): where the inner edges of the runs either side meet the landing (for a U, midway across the well
between the two flights). Each turn's **turning room** is the radius of the largest arc around that corner, swept
through the turn's angle on the far side from it (a half-disc for a U, a quarter-disc for an L), that fits on one of the
landing's levels: the flat part a robot turns on (02d's S3). A landing's clear circle is kept beside it. A stepped
landing's step is a riser, on a turn (02d's S1). Whole-flight outlines misread a stair
modelled as one flight with its landing inside it (#506 read as winding); treads don't.

The model's own type (IfcStair.PredefinedType) is kept beside it, and a disagreement noted: on Building A 5 of 9 stairs
leave it NOTDEFINED, which is why the type comes from the geometry.
"""

import math
from statistics import median

import numpy as np
from shapely import MultiPoint
from shapely.geometry import Polygon
from shapely.ops import unary_union

UP = 0.9                  # a face whose normal's z is above this faces up: a tread or a platform
LEVEL = 0.02              # m: upward faces within this height are one level
PLATFORM = 1.8            # a level larger than this many typical treads is a platform (a landing)
STEP = 0.25               # m: platforms within this height of each other are one landing (stepped if more than one level)
TREAD = 0.10              # m: upward faces within this height are one tread: a tread over its riser board's top edge
                          # (Building A: a 0.05 m² edge 5 cm below each 0.27 m² tread; Building I: 0.09 m², 8 cm below)
                          # is one step, not two. Still under any rise (codes: 0.15 m and up)
RECTANGLE = 0.85          # a tread filling less than this share of its smallest rotated rectangle is a winder
CLOSED = 0.7              # a riser whose gap is this share covered by faces facing down the stair is closed; less, open
                          # (19 buildings: closed 0.78-1.0, open 0.23-0.34, the tread's own thickness)
SEEN = 0.1                # under this share no face was found, not even a tread's edge: the riser isn't read
UPRIGHT = 0.1             # a face whose normal's z is under this is vertical
FACING = 0.9              # a vertical face whose normal is this close to the way down the stair faces the climber
QUARTER = (60, 120)       # degrees between two runs: a quarter turn
HALF = 150                # degrees and more: a half turn
SAME = 30                 # degrees and less: the next run goes on the same way
CLEAR = 0.01              # m: the precision of a landing's clear circle and turning room
SLIDE = 0.3               # m: how far the corner may move into the landing to clear a newel or a notch
EDGE = 0.03               # m: the inner corner sits on the landing's edge; the landing is grown this much to hold it


def mesh(f, elements):
    """{step id: (vertices (n, 3), faces (m, 3))} in world coordinates, from the geometry iterator."""
    import ifcopenshell.geom
    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    out = {}
    it = ifcopenshell.geom.iterator(settings, f, 1, include=elements) if elements else None
    if it is not None and it.initialize():
        while True:
            s = it.get()
            v = np.array(s.geometry.verts).reshape(-1, 3)
            t = np.array(s.geometry.faces).reshape(-1, 3)
            if len(t) and np.isfinite(v).all():
                out[s.id] = (v, t)
            if not it.next():
                break
    return out


def plan(v):
    """A body's outline seen from above: the hull of its vertices."""
    return MultiPoint(v[:, :2]).convex_hull


def levels(eid, v, t):
    """[(height, plan polygon, element id)]: the body's upward faces, grouped by height."""
    tri = v[t]
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    norm = np.linalg.norm(n, axis=1)
    up = (norm > 1e-9) & (n[:, 2] / np.where(norm > 0, norm, 1) > UP)
    groups = {}
    for k in np.where(up)[0]:
        z = float(tri[k][:, 2].mean())
        key = round(z / LEVEL)
        groups.setdefault(key, []).append((z, Polygon(tri[k][:, :2])))
    out = []
    for g in groups.values():
        shape = unary_union([p.buffer(0.001) for _, p in g if p.area > 1e-6]).buffer(-0.001)
        if not shape.is_empty and shape.area > 0.01:
            out.append((round(sum(z for z, _ in g) / len(g), 3), shape, eid))
    return out


def vertical(v, t):
    """(triangles, unit normals) of a body: riser_cover's faces."""
    tri = v[t]
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    norm = np.linalg.norm(n, axis=1)
    ok = norm > 1e-9
    return tri[ok], n[ok] / norm[ok][:, None]


def clear_circle(shape):
    """The diameter of the largest circle that fits in a shape (m)."""
    if shape.is_empty or shape.area == 0:
        return 0.0
    lo, hi = 0.0, math.sqrt(shape.area)
    while hi - lo > CLEAR / 2:
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if not shape.buffer(-mid).is_empty else (lo, mid)
    return round(2 * lo, 2)


def rectangular(shape):
    box = shape.minimum_rotated_rectangle
    return box.area == 0 or shape.area / box.area >= RECTANGLE


def heading(a, b):
    d = np.array(b.centroid.coords[0]) - np.array(a.centroid.coords[0])
    n = float(np.hypot(*d))
    return (d / n).tolist() if n > 1e-6 else None


def angle(a, b):
    if a is None or b is None:
        return None, "unknown"
    deg = round(math.degrees(math.acos(max(-1.0, min(1.0, a[0] * b[0] + a[1] * b[1])))))
    kind = "none" if deg <= SAME else "half" if deg >= HALF else "quarter" if QUARTER[0] <= deg <= QUARTER[1] else "other"
    return deg, kind


def riser_cover(lower, upper, faces):
    """The share of the gap between two treads, (z, plan polygon), covered by vertical faces facing down the stair.
    faces: [(triangles (n, 3, 3), unit normals (n, 3))] of the stair's bodies."""
    d = heading(lower[1], upper[1])
    if d is None or upper[0] <= lower[0]:
        return None
    d = np.array(d)
    side = np.array([-d[1], d[0]])
    p0, p1 = (float(np.dot(s[1].centroid.coords[0], d)) for s in (lower, upper))
    xy = np.array(upper[1].exterior.coords if upper[1].geom_type == "Polygon" else upper[1].convex_hull.exterior.coords)
    width = float(np.ptp(xy @ side))
    covered = 0.0
    for tri, n in faces:
        z = tri[:, :, 2]
        at = tri[:, :, :2].mean(axis=1) @ d
        keep = (np.abs(n[:, 2]) < UPRIGHT) & (n[:, :2] @ d < -FACING) & (at > p0) & (at <= p1) \
               & (z.max(axis=1) > lower[0]) & (z.min(axis=1) < upper[0])
        for t in tri[keep]:
            lo, hi = t[:, 2].min(), t[:, 2].max()
            share = (min(hi, upper[0]) - max(lo, lower[0])) / (hi - lo) if hi > lo else 0.0
            covered += 0.5 * float(np.linalg.norm(np.cross(t[1] - t[0], t[2] - t[0]))) * share
    gap = (upper[0] - lower[0]) * width
    cover = covered / gap if gap > 0 else 0.0
    return round(float(cover), 2) if cover >= SEEN else None


def riser_kind(covers):
    kinds = {"closed" if c >= CLOSED else "open" for c in covers if c is not None}
    return None if not kinds else kinds.pop() if len(kinds) == 1 else "mixed"


def sector(p, a0, sweep, radius, sense):
    """The arc around p from angle a0 (radians) through sweep, clockwise if sense < 0, as a polygon."""
    n = max(4, int(math.degrees(sweep) / 5))
    arc = [(p[0] + radius * math.cos(a0 + sense * sweep * k / n), p[1] + radius * math.sin(a0 + sense * sweep * k / n))
           for k in range(n + 1)]
    return Polygon([tuple(p)] + arc)


def turning_room(last, first, da, db, flats):
    """(radius m, inner corner [x, y], arc [start deg, sweep deg, sense]): the room to turn from run A (its last tread,
    its direction da) to run B (its first tread, db) on a landing's flat levels: the largest arc around the inner corner,
    swept through the turn on the side away from it, that fits on one level. None where the turn can't be placed."""
    if da is None or db is None:
        return None, None, None
    da, db = np.array(da), np.array(db)
    ca, cb = (np.array(t.centroid.coords[0]) for t in (last, first))
    side = da[0] * (cb - ca)[1] - da[1] * (cb - ca)[0]          # > 0: B is to A's left, the stair turns left
    sense = 1 if side > 0 else -1
    rot = lambda v: np.array([-v[1], v[0]]) * sense                # a quarter turn toward the turn's inside
    sa, sb = rot(da), rot(db)
    pa = max(np.array(last.exterior.coords if last.geom_type == "Polygon" else last.convex_hull.exterior.coords),
             key=lambda q: (round(float(q @ sa), 2), float(q @ da)))         # A's last tread: inner side, landing edge
    qb = np.array(first.exterior.coords if first.geom_type == "Polygon" else first.convex_hull.exterior.coords)
    pb = max(qb, key=lambda q: (round(float(q @ sb), 2), -float(q @ db)))     # B's first tread: inner side, landing edge
    corner = (pa + pb) / 2
    a0 = math.atan2(-sa[1], -sa[0])                                 # the robot starts on the far side of the corner
    a1 = math.atan2(-sb[1], -sb[0])
    sweep = ((a1 - a0) * sense) % (2 * math.pi) or math.pi
    middle = a0 + sense * sweep / 2
    inward = np.array([math.cos(middle), math.sin(middle)])        # from the corner into the landing, mid-turn
    best, at = 0.0, corner
    for flat in flats:
        room = flat.buffer(EDGE)
        # a newel, or a notch at the well, sets the landing's edge back from the flights' ends: slide the corner into
        # the landing, up to SLIDE, and keep where the arc is largest (the robot pivots just clear of the newel)
        for k in range(int(SLIDE / CLEAR) + 1):
            c = corner + inward * k * CLEAR
            lo, hi = 0.0, 3.0
            while hi - lo > CLEAR / 2:
                mid = (lo + hi) / 2
                lo, hi = (mid, hi) if room.contains(sector(c, a0, sweep, mid, sense)) else (lo, mid)
            if lo > best:
                best, at = lo, c
            elif best > EDGE and lo < best - CLEAR:
                break                                                # past the newel: the room only shrinks now
    return round(best, 2), [round(float(x), 3) for x in at], [round(math.degrees(a0)), round(math.degrees(sweep)), sense]


def read(stair_levels, faces=()):
    """(runs, landings, turns, treads): the stair's levels, in order of height, split into runs of treads and the
    landings between them. faces (riser_cover's) give each run's risers."""
    merged = []                                                  # (top z, [(shape, eid)], lowest z)
    for lv in sorted(stair_levels, key=lambda l: l[0]):
        if merged and lv[0] - merged[-1][2] < TREAD:
            merged[-1] = (lv[0], merged[-1][1] + [(lv[1], lv[2])], merged[-1][2])
        else:
            merged.append((lv[0], [(lv[1], lv[2])], lv[0]))
    # a merged level belongs to the element with its largest face: the landing slab, not the riser edge below it
    stair_levels = [(z, unary_union([s for s, _ in faces]), max(faces, key=lambda p: p[0].area)[1]) for z, faces, _ in merged]
    treads = [l for l in stair_levels if l[1].area < 1.0] or stair_levels
    if not treads:
        # A stair with no horizontal faces at all (a flight with no body, 2026-11-29: a converted Swiss Dwellings stair):
        # nothing to read, and one unreadable stair mustn't stop the building's other elements.
        return [], [], [], []
    typical = median(l[1].area for l in treads)
    seq = []                                                     # ("tread" | "landing", [levels])
    for lv in stair_levels:
        platform = lv[1].area > PLATFORM * typical
        if platform and seq and seq[-1][0] == "landing" and lv[0] - seq[-1][1][-1][0] <= STEP:
            seq[-1][1].append(lv)
        elif platform:
            seq.append(("landing", [lv]))
        elif seq and seq[-1][0] == "run":
            seq[-1][1].append(lv)
        else:
            seq.append(("run", [lv]))
    runs, landings, ends, lv_of = [], [], [], []                            # ends: each run's (first tread, last tread)
    for kind, lvs in seq:
        if kind == "run":
            ends.append((lvs[0][1], lvs[-1][1]))
            first, last = lvs[0][1], lvs[-1][1]
            covers = [riser_cover(a, b, faces) for a, b in zip(lvs, lvs[1:])] if len(faces) else []
            runs.append(dict(risers=riser_kind(covers), riser_cover=covers, treads=len(lvs), elements=sorted({l[2] for l in lvs}), from_z=lvs[0][0], to_z=lvs[-1][0],
                             direction=heading(first, last) if len(lvs) > 1 else None,
                             start=[round(c, 3) for c in first.centroid.coords[0]], end=[round(c, 3) for c in last.centroid.coords[0]],
                             winders=sum(1 for l in lvs if not rectangular(l[1]))))
        else:
            lv_of.append(lvs)
            heights = [l[0] for l in lvs]
            landings.append(dict(element=lvs[0][2], elements=sorted({l[2] for l in lvs}), levels=heights,
                                 step=round(max(heights) - min(heights), 3) if len(lvs) > 1 else None,
                                 clear_circle=max(clear_circle(l[1]) for l in lvs),
                                 outline=[[round(x, 3), round(y, 3)] for x, y in unary_union([l[1] for l in lvs]).convex_hull.exterior.coords]))
    turns, r = [], 0
    for kind, _ in seq:                                          # the runs either side of each landing
        if kind == "run":
            r += 1
        elif 0 < r < len(runs):
            deg, k = angle(runs[r - 1]["direction"], runs[r]["direction"])
            land = landings[len(turns)] if len(turns) < len(landings) else None
            room = corner = arc = None
            if land and k not in ("none", "unknown"):
                flats = [l[1] for l in lv_of[len(turns)]]
                room, corner, arc = turning_room(ends[r - 1][1], ends[r][0], runs[r - 1]["direction"], runs[r]["direction"], flats)
            turns.append(dict(angle=deg, kind=k, landing=land, turning_room=room, corner=corner, arc=arc))
    return runs, landings, turns, treads


def classify(f):
    """[{id, name, ifc_type, type, risers, runs, landings, turns, note}] for every IfcStair with flights."""
    import ifcopenshell.util.element as ue
    stairs = [(s, [p for p in ue.get_decomposition(s) if p.is_a("IfcStairFlight") or
                   (p.is_a("IfcSlab") and str(p.PredefinedType) == "LANDING")]) for s in f.by_type("IfcStair")]
    bodies = mesh(f, [p for _, parts in stairs for p in parts])
    out = []
    for s, parts in stairs:
        if not any(p.is_a("IfcStairFlight") and p.id() in bodies for p in parts):
            continue
        lvls = [lv for p in parts if p.id() in bodies for lv in levels(f"#{p.id()}", *bodies[p.id()])]
        runs, landings, turns, _ = read(lvls, [vertical(*bodies[p.id()]) for p in parts if p.id() in bodies])
        winders = sum(r["winders"] for r in runs)
        ifc_type = str(s.PredefinedType or "NOTDEFINED")
        if "SPIRAL" in ifc_type:
            kind = "spiral"
        elif winders and not any(t["kind"] in ("half", "quarter") for t in turns):
            kind = "winding"
        elif any(t["kind"] == "half" for t in turns):
            kind = "half-turn"
        elif any(t["kind"] in ("quarter", "other") for t in turns):
            kind = "quarter-turn"
        else:
            kind = "straight run"
        said = {"STRAIGHT_RUN_STAIR": "straight run", "TWO_STRAIGHT_RUN_STAIR": "straight run", "HALF_TURN_STAIR": "half-turn",
                "QUARTER_TURN_STAIR": "quarter-turn", "TWO_QUARTER_TURN_STAIR": "quarter-turn", "SPIRAL_STAIR": "spiral"}.get(ifc_type)
        notes = [f"the model says {ifc_type}" if said and said != kind else "the model records no type" if not said else None]
        notes += [f"stepped landing: {l['step']:.2f} m step at {min(l['levels']):.2f} m" for l in landings if l["step"]]
        notes += [f"{winders} winders" if winders and kind != "winding" else None]
        risers = riser_kind([c for r in runs for c in r["riser_cover"]])
        notes += [f"{risers} risers" if risers in ("open", "mixed") else None]
        out.append(dict(id=f"#{s.id()}", name=s.Name or "", ifc_type=ifc_type, type=kind, risers=risers, runs=runs, landings=landings,
                        turns=turns, note="; ".join(n for n in notes if n) or None))
    return out
