"""05 step 2, elements: the element nodes and their arcs (definition §2, §3).

For each knowledge-graph element adjacent to a space or the site (bot:adjacentElement) that lets a body cross:

    door      elt:Door, role Internal, Entrance or FireEscape (no role: taken as Internal, reported noRole)
    front     elt:Door, role UnitFrontDoor: joins its flat (elt:frontDoor) and the zone on its other side
    stair     elt:Stair, one element (flights and landings included, ontology v5)
    ramp, lift, opening   elt:Ramp, elt:Lift, elt:Opening (03 doesn't read them yet; lifts and doorless joins between
                          common spaces come from 04c meanwhile)

and for each zone it touches, two arcs: approach (zone -> element) and leave (element -> zone).

Kept and reported: an element with one end (oneEnd), so the gap shows in every figure; a front door onto the street
(frontOnSite); an entrance above the lowest storey that has one (entranceAboveGround); a lift the navigation graph has
and the knowledge graph doesn't (liftFromNavigation), and the element kinds 03 doesn't read yet (notInKnowledgeGraph). Left out and reported: both ends in one zone (selfLoop), more than
two (manyEnds), a front door with no zone on its other side (frontNotOnCommon). Left out and counted: cupboard doors,
doors inside a flat, a flat's other doors.

    add(build)
"""

from importlib import import_module

from _lib_.inputs import bare

zone_node = import_module("01_zones").zone_node

KIND = {"elt:Door": "door", "elt:Stair": "stair", "elt:Ramp": "ramp", "elt:Lift": "lift", "elt:Opening": "opening"}
DOOR_ROLES = {"Internal": "door", "Entrance": "door", "FireEscape": "door", "UnitFrontDoor": "front"}


def add(b):
    i, g = b.inputs, b.g
    for el, ends in sorted(i.adjacent.items()):
        n = i.node[el]
        if n["type"] not in KIND:
            continue                                            # a wall or anything else adjacent: crosses nothing
        kind, role = KIND[n["type"]], n.get("role")
        if kind == "door":
            if role == "Cupboard":
                b.out_of_scope["cupboard door"] += 1
                continue
            if role is None:
                b.report("noRole", "02a gave it no role: taken as an internal door", element=bare(el))
                role = "Internal"
            kind = DOOR_ROLES[role]

        zones, lost = [], []
        for s in ends:
            z = zone_node(i, s)
            (lost if z is None else zones).append(s if z is None else z)
        for s in lost:
            b.report("noZone", f"adjacent to {bare(s)}, which is in no zone (02c): that side is left out",
                     element=bare(el), space=bare(s))
        zones = sorted(set(zones))
        if not zones:
            continue                                            # adjacent only to spaces in no zone: nothing to join

        if kind == "front":
            flat = bare(i.front_of[el]) if el in i.front_of else None
            others = [z for z in zones if z != flat]
            if flat is None or not others or any(g.nodes[z]["type"] == "flat" for z in others):
                b.report("frontNotOnCommon", f"front door between {zones}: needs its flat and a common space or the street",
                         element=bare(el))
                continue
            if "site" in others:
                b.report("frontOnSite", f"{flat}'s front door opens onto the street: linked to the site (pending decision 4)",
                         element=bare(el))
            zones = sorted({flat, *others})
            g.nodes[flat]["frontDoors"].append(bare(el))
        elif any(g.nodes[z]["type"] == "flat" for z in zones):
            b.out_of_scope["door inside a flat" if len(zones) == 1 else "a flat's other door"] += 1
            continue

        if len(ends) >= 2 and len(zones) == 1:
            b.report("selfLoop", f"both ends in {zones[0]}", element=bare(el))
            continue
        if len(zones) > 2 and kind != "lift":
            b.report("manyEnds", f"adjacent to {zones}", element=bare(el))
            continue
        if len(zones) == 1:
            b.report("oneEnd", f"only {zones[0]} is adjacent in the knowledge graph; kept, with that one link",
                     element=bare(el))

        e = bare(el)
        g.add_node(e, layer="element", type=kind, ref=el, name=n.get("name"), storey=i.storey_of.get(el),
                   x=n.get("x"), y=n.get("y"), z=n.get("z"), **({"role": role} if kind == "door" else {}),
                   **({"flat": bare(i.front_of[el])} if kind == "front" else {}))
        for z in zones:
            g.add_edge(z, e, role="approach")
            g.add_edge(e, z, role="leave")

    place_flats(b)
    entrances_above_ground(b)
    lifts_from_navigation(b)
    openings_from_navigation(b)
    kinds_not_read(b)


def place_flats(b):
    """A flat node drawn at its first front door: its rooms are not in the graph, and its door is where it is met."""
    g = b.g
    for f in b.zones("flat"):
        doors = g.nodes[f]["frontDoors"]
        if doors:
            d = g.nodes[doors[0]]
            g.nodes[f].update(storey=d["storey"], x=d["x"], y=d["y"], z=d["z"])


def entrances_above_ground(b):
    """Report an element joining the site above the lowest storey that has one: Building A's roof door (Level 5,
    role Entrance) is outside but not the street. A finding, not a gate: kept until pending decision 3."""
    g = b.g
    at_site = [e for e in g.successors("site")]
    if not at_site:
        return
    lowest = min(g.nodes[e]["z"] for e in at_site)
    for e in at_site:
        if g.nodes[e]["z"] - lowest > 2.0:          # metres: more than a storey's rise above the lowest entrance
            b.report("entranceAboveGround", f"joins the street at {g.nodes[e]['storey']}, "
                                            f"{g.nodes[e]['z'] - lowest:.1f} m above the lowest entrance", element=e)


def lifts_from_navigation(b):
    """Each lift on the navigation graph (04c step 5) as a lift element node joining the common spaces of its stops,
    when the knowledge graph has none: 03 doesn't read lifts yet (elt:Lift, notRead). Its use is 03_use's capability
    rule (liftAccess), its witness its stops (04_navigation). Reported liftFromNavigation.

    Until 2026-12-13 they were only reported (notInKnowledgeGraph), so the access graph had no lift and C2 and C3 were
    judged as if they had to climb: 640's lift 1 serves 10 floors, and its upper flats failed on climbsStairs. A stop
    in a flat or in no zone is left out (a flat meets only its front door); a lift with fewer than two common stops
    joins nothing and is reported liftOneStop."""
    i, g = b.inputs, b.g
    if any(g.nodes[e]["type"] == "lift" for e in b.elements()):
        return
    nav = i.nav
    room_at, storey_at = nav["node_fields"].index("room"), nav["node_fields"].index("storey")
    for lift in nav.get("lifts", []):
        name, stops = lift["name"], lift["stops"]
        zones = {}
        for s in stops:
            r = nav["nodes"][s][room_at]
            z = zone_node(i, f"space/{r}") if r is not None else None
            if z is not None and g.nodes[z]["type"] == "space":
                zones.setdefault(z, s)
        if len(zones) < 2:
            b.report("liftOneStop", f"{name}: {len(zones)} of its {len(stops)} stops in a common space; left out",
                     element=name)
            continue
        low = min(zones.values(), key=lambda s: nav["nodes"][s][2])
        g.add_node(name, layer="element", type="lift", ref=f"lift/{name}", name=name, storey=nav["nodes"][low][storey_at],
                   x=lift["x"], y=lift["y"], z=nav["nodes"][low][2], stops=sorted(zones.values()))
        for z in sorted(zones):
            g.add_edge(z, name, role="approach")
            g.add_edge(name, z, role="leave")
        b.report("liftFromNavigation", f"{name}: {len(zones)} stops from the navigation graph (03 doesn't read lifts "
                                       "yet)", element=name)


OPEN_KINDS = {"floor", "grid", "stitch"}     # 04c link kinds that cross a room boundary on the level, with no door


def openings_from_navigation(b):
    """Each pair of common spaces the navigation graph joins with no door between them (a link of OPEN_KINDS across a
    room boundary) and no element of the knowledge graph joins: an opening element node between the two. 03 doesn't
    read elt:Opening yet. Its witness is the links' end nodes (04_navigation). Reported openingFromNavigation.

    Until 2026-12-13 such spaces were not joined at all: 18287's staircase (R28) meets its corridor (R29) with no door,
    so from the street no type reached any of its 9 front doors (0% for every type), while the navigation graph and
    the planner went through. 8, 41 and 16172 have the same kind of join."""
    i, g = b.inputs, b.g
    nav = i.nav
    room_at, storey_at = nav["node_fields"].index("room"), nav["node_fields"].index("storey")
    kind_at, door_at = nav["edge_fields"].index("kind"), nav["edge_fields"].index("door")
    space = {x for x in b.zones("space")}
    joined = {frozenset(g.predecessors(e)) & space for e in b.elements()}
    ends = {}
    for e in nav["edges"]:
        if e[kind_at] not in OPEN_KINDS or e[door_at] is not None:
            continue
        ra, rc = nav["nodes"][e[0]][room_at], nav["nodes"][e[1]][room_at]
        if ra in space and rc in space and ra != rc:
            ends.setdefault(tuple(sorted((ra, rc))), set()).update(e[:2])
    for (ra, rc), nodes in sorted(ends.items()):
        if any({ra, rc} <= j for j in joined):
            continue                                            # a door or stair already joins them
        first = nav["nodes"][min(nodes)]
        e = f"opening {ra}-{rc}"
        g.add_node(e, layer="element", type="opening", ref=f"opening/{ra}-{rc}", name=e, storey=first[storey_at],
                   x=first[0], y=first[1], z=first[2], stops=sorted(nodes))
        for z in (ra, rc):
            g.add_edge(z, e, role="approach")
            g.add_edge(e, z, role="leave")
        b.report("openingFromNavigation", f"{ra} and {rc} meet with no door on the navigation graph (03 doesn't read "
                                          "openings yet)", element=e)


def kinds_not_read(b):
    """The knowledge graph's notes on element kinds it doesn't read yet, passed on."""
    # The knowledge graph's own notes on element kinds it doesn't read yet, passed on: on Building B the stair cores
    # meet their corridors through doorless openings, so without elt:Opening the graph falls into 5 pieces.
    for r in b.inputs.kg.get("reported", []):
        if r.get("kind") == "notRead" and r.get("element") in ("elt:Opening", "elt:Ramp", "elt:Lift"):
            b.report("notInKnowledgeGraph", f"{r['element']}: {r['why']} (03)")
