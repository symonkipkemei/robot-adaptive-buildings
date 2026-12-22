"""Step 02b: classify the rooms. Circulation or room for now, from each room's shape.

    compactness   TopologicPy's Face.Compactness on the room's footprint, depthmap method (4πA/P²):
                  a square scores 0.79, a 2:1 rectangle 0.70, a 4:1 one 0.50, a corridor less
    width         the diameter of the widest circle that fits in the footprint: a corridor's width
    shape         circulation when it is a stair room (01's "stair"), or long and thin (compactness
                  below CIRCULATION) and as wide as a passage (WALKABLE to PASSAGE); otherwise room.
                  Width keeps an L-shaped room out (Building A, 2026-11-14: its L-shaped rooms are 0.39-0.44
                  compact but 2.7-2.9 m wide, its corridors 1.3-1.6 m; R26 was read as circulation), and a
                  sliver too narrow to walk along (0.5 m: a duct or wardrobe).
                  Then circulation spreads, through open connections only (a doorway with no leaf, a storefront
                  panel, a wall-less edge between rooms), into any room as wide as a passage that is a way through:
                  connected to at least two spaces (the outside counts, for an entrance room). A short piece of passage is as compact as a small room;
                  where it sits is what makes it circulation (user, 2026-11-15: Building A's vestibule R195, passage
                  R186, landing R184 and R30). A door with a leaf stops it, so a flat's own hall, behind its front
                  door, stays in the flat.

Room names are not read: O2 checks the classes against them. To grow into O2 §5.1's classes (public,
private, auxiliary, then function), this step will read 02a's entrances and doors as well, for depth
from the entrance, degree, and which side of a flat's front door a room is on.

Reads 01's <outputs>/01-building-data/shared/data-assets/<case>/spatial/spaces.json and 02a's entrance rooms (if 02a has run). Writes outputs/<case>/rooms.json.

    python room_classification.py [case ...]     # default: every case 05 extracted
"""

import json
import sys
from collections import Counter
from pathlib import Path

from topologicpy.Face import Face
from topologicpy.Vertex import Vertex
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))   # pipeline/: pipeline_outputs
from pipeline_outputs import outputs  # noqa: E402

HERE = Path(__file__).parent
SPACES = outputs("01-building-data/shared/data-assets")
OUTPUTS = outputs("02-building-analysis/02b-room-classification")

# Compactness below this is circulation: longer than about 5:1. Building C leaves a gap from 0.34
# (its two entrance halls) to 0.50 (1.6 m² closets, about 4:1); this sits in it. Calibrate on the cases.
CIRCULATION = 0.45
WALKABLE = 0.7       # m: narrower than this no one walks along it (Building A's 1.4 m² slivers are 0.5-0.58 m)
THROUGH = 2          # a passage room joins at least this many spaces (the outside counts, for an entrance room): not a dead end
NO_WALL_GAP = 0.02   # m: rooms closer than this, along at least MIN_SHARED_EDGE, have no wall between them (as 02c)
MIN_SHARED_EDGE = 0.5
OPENING = ("opening", "door-frame", "door frame")   # a door family named so has no leaf (Revit's Door-Opening, M_Door-Frame)
PASSAGE = 2.2        # m: wider than this it is a room you can furnish (Building A: corridors 1.3-1.6 m, L-shaped rooms 2.7-2.9 m)


def compactness(footprint):
    """Compactness of a footprint from spaces.json; a room in several pieces takes its largest.
    None when no ring makes a face (Building H has such a room): the room is then left unclassified."""
    rings = [footprint] if isinstance(footprint[0][0], (int, float)) else footprint
    faces = [Face.ByVertices([Vertex.ByCoordinates(p[0], p[1], 0) for p in ring[:-1]], silent=True) for ring in rings]
    faces = [f for f in faces if f]
    if not faces:
        return None
    return Face.Compactness(max(faces, key=Face.Area), method="depthmap", silent=True)


def width(footprint):
    """Diameter of the widest circle inside a footprint (its largest piece), in m; None with no valid ring."""
    import shapely
    from shapely.geometry import Polygon
    rings = [footprint] if isinstance(footprint[0][0], (int, float)) else footprint
    pieces = [Polygon([p[:2] for p in ring]).buffer(0) for ring in rings]
    pieces = [p for p in pieces if not p.is_empty]
    if not pieces:
        return None
    return round(2 * shapely.maximum_inscribed_circle(max(pieces, key=lambda p: p.area)).length, 3)


STACKED = 0.5        # a room over a stair room, overlapping this share of the larger, is its landing (as 02c's stacking)


def landings(spaces):
    """Rooms on the storey above a stair room, over most of it: the top landing a stair arrives at (Building A's R129,
    over the west stair's R95, holds no flight of its own). Climbs: a landing over a landing is one too."""
    from shapely.geometry import Polygon
    rings = lambda fp: [fp] if isinstance(fp[0][0], (int, float)) else fp
    shape = {r["id"]: Polygon(rings(r["footprint"])[0]).buffer(0) for r in spaces["rooms"]}
    order = {s: i for i, s in enumerate(sorted({r["storey"] for r in spaces["rooms"]},
                                               key=lambda s: min(r["z"] for r in spaces["rooms"] if r["storey"] == s)))}
    core = {r["id"] for r in spaces["rooms"] if r.get("stair")}
    found, grew = set(), True
    while grew:
        grew = False
        for r in spaces["rooms"]:
            if r["id"] in core or r["id"] in found:
                continue
            for c in spaces["rooms"]:
                if (c["id"] in core or c["id"] in found) and order[r["storey"]] == order[c["storey"]] + 1 and \
                        shape[r["id"]].intersection(shape[c["id"]]).area >= STACKED * max(shape[r["id"]].area, shape[c["id"]].area):
                    found.add(r["id"]); grew = True
                    break
    return found


def shape_of(room, c, w):
    """(shape, why) for one room."""
    if room.get("lift"):
        return "circulation", "a lift shaft: 04 recovered it behind a lift's landing doors"
    if room.get("stair"):
        return "circulation", "a stair room: a stair stands in it (01), or 04 recovered it for a stair core"
    if room.get("landing"):
        return "circulation", "a stair's top landing: over a stair room, on the storey above"
    if c is None:
        return None, "no valid footprint"
    if c < CIRCULATION and w is not None and WALKABLE <= w <= PASSAGE:
        return "circulation", f"long and thin ({c:.2f} < {CIRCULATION}), {w:.2f} m wide"
    if c < CIRCULATION:
        return "room", f"long ({c:.2f}) but {w:.2f} m wide: " + ("too narrow to walk along" if w < WALKABLE else "a room, not a passage")
    return "room", f"compact ({c:.2f})"


def leafless(door):
    """A door with no leaf: placed by its hole (01's "opening": doorways, panels, recovered openings), or of a family
    named as an opening even when its frame gives it a body (Building A's D1013, a Door-Opening; user, 2026-11-15)."""
    family = (door.get("name") or "").split(":")[0].lower()
    return bool(door.get("opening")) or any(word in family for word in OPENING)


def connections(spaces):
    """({room: rooms joined by any passable door or wall-less edge}, {room: rooms joined openly: no leaf, or no wall})."""
    from itertools import combinations
    from shapely.geometry import Polygon
    any_, open_ = {}, {}
    def join(table, a, b):
        table.setdefault(a, set()).add(b); table.setdefault(b, set()).add(a)
    for d in spaces["doors"]:
        if d["passable"]:
            for a, b in combinations(sorted(set(d["rooms"])), 2):
                join(any_, a, b)
                if leafless(d):
                    join(open_, a, b)
    rings = lambda fp: [fp] if isinstance(fp[0][0], (int, float)) else fp
    shapes = {r["id"]: Polygon(rings(r["footprint"])[0]).buffer(0) for r in spaces["rooms"]}
    by = {}
    for r in spaces["rooms"]:
        by.setdefault(r["storey"], []).append(r["id"])
    for ids in by.values():
        for a, b in combinations(ids, 2):
            if shapes[a].distance(shapes[b]) <= NO_WALL_GAP and \
                    shapes[a].buffer(NO_WALL_GAP).intersection(shapes[b].buffer(NO_WALL_GAP)).length / 2 >= MIN_SHARED_EDGE:
                join(any_, a, b); join(open_, a, b)
    return any_, open_


def spread(rooms, spaces, entrance_rooms):
    """Circulation through open connections into passage-wide rooms that are a way through; updates rooms in place."""
    by_id = {r["id"]: r for r in rooms}
    any_, open_ = connections(spaces)
    changed = True
    while changed:
        changed = False
        for r in rooms:
            if r["shape"] != "room" or r["width"] is None or not WALKABLE <= r["width"] <= PASSAGE:
                continue
            via = sorted(o for o in open_.get(r["id"], ()) if by_id[o]["shape"] == "circulation")
            spaces_joined = len(any_.get(r["id"], ())) + (r["id"] in entrance_rooms)
            if via and spaces_joined >= THROUGH:
                r["shape"], r["why"] = "circulation", (f"a way through ({r['width']:.2f} m wide): open to {', '.join(via)}, "
                                                       f"joining {spaces_joined} spaces" + (" with the outside" if r["id"] in entrance_rooms else ""))
                changed = True


def run(case, out=OUTPUTS):
    """Classifies one case's rooms; writes and returns rooms.json. A room with no valid footprint gets shape None."""
    spaces = json.load(open(SPACES / case / "spatial" / "spaces.json"))
    rooms = []
    top = landings(spaces)
    for r in spaces["rooms"]:
        r = r | ({"landing": True} if r["id"] in top else {})
        c = compactness(r["footprint"])
        w = width(r["footprint"])
        shape, why = shape_of(r, c, w)
        rooms.append(dict(id=r["id"], name=r["name"], storey=r["storey"], area=r["area"], compactness=c, width=w,
                          shape=shape, why=why))
    elements = outputs("02-building-analysis/02a-element-classification") / case / "elements.json"
    spread(rooms, spaces, set(json.load(open(elements))["entrance_rooms"]) if elements.exists() else set())
    result = dict(case=case, circulation_below=CIRCULATION, circulation_width=[WALKABLE, PASSAGE], shapes=dict(Counter(r["shape"] or "unclassified" for r in rooms)),
                  unclassified=[r["id"] for r in rooms if r["shape"] is None], rooms=rooms)
    (out / case).mkdir(parents=True, exist_ok=True)
    json.dump(result, open(out / case / "rooms.json", "w"), indent=1)
    return result


if __name__ == "__main__":
    cases = sys.argv[1:] or sorted(p.name for p in SPACES.iterdir() if (p / "spatial" / "spaces.json").exists())
    if not cases:
        sys.exit(f"No spaces in {SPACES}: run 05 export_assets.py first.")
    for case in cases:
        if not (SPACES / case / "spatial" / "spaces.json").exists():
            sys.exit(f"No {SPACES / case / 'spatial' / 'spaces.json'}: run 05 export_assets.py on {case} first.")
        result = run(case)
        print(f"{case}: {result['shapes']}")
        if result["unclassified"]:
            print(f"  no valid footprint, left unclassified: {', '.join(result['unclassified'])}")
        for r in sorted((r for r in result["rooms"] if r["compactness"] is not None), key=lambda r: r["compactness"])[:4]:
            print(f"  {r['id']:5s} {r['storey']:8s} {r['area']:6.2f} m²  compactness {r['compactness']:.2f}  {r['shape']}")
        print(f"  -> {OUTPUTS / case}")
