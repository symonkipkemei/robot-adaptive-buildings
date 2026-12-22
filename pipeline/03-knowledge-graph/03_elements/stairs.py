"""elt:Stair: every stair 02a read, one element each, flights and landings included (ontology v5).

    attributes  stairType · riserType · runs · treads · totalRise · landingStep
    edges       bot:containsElement (its lower storey -> stair), elt:lowerStorey, elt:upperStorey, and
                bot:adjacentElement only from the space each end lands in, never a space it only borders

Each end lands in the space at its floor's height (one riser past its last tread), not merely the one under it in plan:
a flight of steps within one storey (Building A #502, #504) has both ends inside one room's footprint, and only the
height tells the lower room from the raised one.

Where both ends land in one room at floors more than LEVEL_TOL apart (#502 climbs inside the corridor R32 to its
raised east end, which Revit drew as R32), the end off the room's floor lands in a space part, R32-raised (space_part):
the stair joins R32 and R32-raised, and the room's doors at the part's height (D1014, the way into R183) open on the
part. A route from one space to another goes through a door or a stair, never through a wall (user, 2026-12-07).

Reports a stair 02a read no run in (unreadableStair), an end in no space (oneEnd), and both ends in one space
(selfLoop). 02d names a stair by its runs' and landings' parts (#503): those are mapped back to the stair for 04.
"""

import math

from shapely.geometry import Point

from _lib_ import ids
from _lib_.geometry import LEVEL_TOL, landing_levels, room_at, stair_ends, storey_at

PART_INSET = 0.5    # m: a space part's point, this far past the stair end it starts at (inside the room, off the stair)


def split_end(b, room, floors):
    """0 (foot) or 1 (head): the end of a flight inside one room that lands off the room's own floor."""
    rz = b.footprints[room][2]
    return max((0, 1), key=lambda i: abs(floors[i] - rz))


def space_part(b, room, s, foot, head, floors):
    """The id of room's part at the floor one end of stair s lands on, added (once) to the graph: a bot:Space with
    partOf, in the room's storey and zones. The room's doors at that floor move to the part, and b.moved_side says so
    for their one-side checks (04). Reported as spacePart."""
    g, i = b.graph, split_end(b, room, floors)
    rz, floor = b.footprints[room][2], floors[i]
    pid = f"{room}-{'raised' if floor > rz else 'lowered'}"
    if ids.space(pid) in g.nodes:
        return pid
    parent = g.nodes[ids.space(room)]
    end, other = (head, foot) if i else (foot, head)
    dx, dy = end[0] - other[0], end[1] - other[1]
    n = math.hypot(dx, dy) or 1.0
    inset = Point(end[0] + PART_INSET * dx / n, end[1] + PART_INSET * dy / n)
    at = inset if b.footprints[room][1].covers(inset) else Point(end[0], end[1])
    g.node(ids.space(pid), "bot:Space", name=f"{parent.get('name', room)} ({'raised' if floor > rz else 'lowered'} part)",
           x=round(at.x, 3), y=round(at.y, 3), z=round(floor, 3), spaceType=parent.get("spaceType"), use=parent.get("use"),
           partOf=ids.space(room))
    for e in [e for e in g.edges if e["type"] == "bot:hasSpace" and e["target"] == ids.space(room)]:
        g.edge(e["source"], ids.space(pid), "bot:hasSpace")
    moved = []
    for e in g.edges:
        el = g.nodes.get(e["target"], {})
        if (e["type"] == "bot:adjacentElement" and e["source"] == ids.space(room) and el.get("type") == "elt:Door"
                and abs(el["z"] - floor) <= LEVEL_TOL < abs(el["z"] - rz)):
            e["source"] = ids.space(pid)
            b.moved_side[(e["target"], ids.space(room))] = ids.space(pid)
            moved.append(e["target"])
    g.report("spacePart", element=ids.space(pid), why=f"{s['id']} climbs inside space/{room} to a floor at {floor:.2f} m "
             f"(the room's is {rz:.2f} m): cut out as its own space; doors moved to it: {', '.join(moved) or 'none'}")
    return pid


def add(b):
    g = b.graph
    for s in b.inputs.elements["stairs"]:
        if not s["runs"]:                       # 02a read no run in it: no node, reported
            g.report("unreadableStair", element=s["id"], why="02a read no run in it")
            continue
        foot, head = stair_ends(s)
        low, high = storey_at(b.storeys, foot[2]), storey_at(b.storeys, head[2])
        sid = g.node(ids.stair(s["id"]), "elt:Stair", name=s["name"].split(":")[0], x=round(foot[0], 3),
                     y=round(foot[1], 3), z=round(foot[2], 3), stairType=s["type"],
                     riserType=s["risers"].title() if s.get("risers") in ("open", "closed") else None,
                     runs=len(s["runs"]), treads=sum(r["treads"] for r in s["runs"]), totalRise=round(head[2] - foot[2], 3),
                     landingStep=next((l["step"] for l in s["landings"] if l.get("step")), None))
        g.edge(ids.storey(low), sid, "bot:containsElement")
        g.edge(sid, ids.storey(low), "elt:lowerStorey")
        g.edge(sid, ids.storey(high), "elt:upperStorey")
        floors = landing_levels(s)
        rooms = [room_at(b.footprints, storey, x, y, floor) for (x, y, _), floor, storey in zip((foot, head), floors, (low, high))]
        if rooms[0] is not None and rooms[0] == rooms[1] and abs(floors[1] - floors[0]) > LEVEL_TOL:
            rooms[split_end(b, rooms[0], floors)] = space_part(b, rooms[0], s, foot, head, floors)
        ends = []
        for room, storey in zip(rooms, (low, high)):
            if room is None:
                g.report("oneEnd", element=sid, why=f"no space holds its end on {storey}")
            elif room not in ends:
                ends.append(room)
                g.edge(ids.space(room), sid, "bot:adjacentElement")
        if len(ends) == 1 and low == high:
            g.report("selfLoop", element=sid, why=f"both ends in space/{ends[0]}, on {low}")
        for part in [e for r in s["runs"] for e in r["elements"]] + [e for l in s["landings"] for e in l["elements"]]:
            b.part_of[part] = sid
