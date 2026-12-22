"""elt:Door: every door 02a classified, with 01's measures, and the zones either side of it.

    attributes  role · clearWidth · overallWidth · operation · external · step (ontology-schema.jsonc, elt:Door)
    edges       bot:containsElement (storey -> door), bot:adjacentElement (each side's space, and the site for an
                entrance or fire escape), elt:frontDoor (flat -> door), elt:opensInto (door -> the side its leaf swings into)

Reads 01's doors (overall width, operation, external) and 02a's (class, clear width, rooms, orientation, step).
Not read yet, reported: `access` and `accessFrom` (a survey); `threshold` (02a's `threshold` is a note on the entrance
step, "step 0.18 m to the floor outside", its number is `step`; the sill height itself is in no input: IFC
ThresholdThickness is empty on all 1,430 door linings).
"""

from _lib_ import ids

# 02a door class -> elt:Door role. "not passable" and "unresolved" have no role: 02a couldn't place them.
ROLE = {"entrance": "Entrance", "fire escape": "FireEscape", "internal": "Internal", "cupboard": "Cupboard"}

# IFC IfcDoorTypeOperationEnum -> elt:Door operation. Only the ones that say which way the leaf goes; NOTDEFINED
# (109 of Building A's 175 doors) and the double doors whose leaves differ are left out until 02a reads the swing.
OPERATION = {"SINGLE_SWING_LEFT": "SwingLeft", "SINGLE_SWING_RIGHT": "SwingRight",
             "SLIDING_TO_LEFT": "SlideLeft", "SLIDING_TO_RIGHT": "SlideRight", "ROLLINGUP": "RollsUp",
             "DOUBLE_DOOR_SINGLE_SWING": "OpensForward"}

OUTSIDE = ("entrance", "fire escape")     # 02a: one room and an outside face; the site is the other side


def add(b):
    g = b.graph
    measured = {d["id"]: d for d in b.inputs.spaces["doors"]}
    unread_operation = 0
    for d in b.inputs.elements["doors"]:
        m, o = measured[d["id"]], d.get("orientation") or {}
        operation = OPERATION.get(o.get("operation") or m.get("operation"))
        unread_operation += operation is None
        did = g.node(ids.door(d["id"]), "elt:Door", name=d["name"], x=round(d["x"], 3), y=round(d["y"], 3),
                     z=round(d["z"], 3), role="UnitFrontDoor" if d["id"] in b.front_of else ROLE.get(d["cls"]),
                     clearWidth=d["clear"], overallWidth=m.get("overall"), operation=operation,
                     external=m.get("external"), step=d.get("step"))
        g.edge(ids.storey(d["storey"]), did, "bot:containsElement")
        if d["cls"] == "not passable":
            # Not an opening, so it joins no spaces: a route from one space to another goes through a door or an
            # opening (user, 2026-12-07). Its rooms are 01's within reach, not its sides: Building A's D1015, a
            # 16"x28" panel, joined R185 0.68 m away, and 05 took it as an internal door every class passed.
            g.report("notPassable", element=did, why=f"02a: {d['rule']}; joins no space")
        else:
            for r in d["rooms"]:
                g.edge(ids.space(r), did, "bot:adjacentElement")
        if d["cls"] in OUTSIDE:
            g.edge(ids.SITE, did, "bot:adjacentElement")
        if d["id"] in b.front_of:
            g.edge(b.front_of[d["id"]], did, "elt:frontDoor")
        opens_into(g, did, d, o.get("opens_into"))
    g.counts["operationUnread"] = unread_operation
    g.report("notRead", element="elt:Door.access", why="access and accessFrom need a survey (E2, E3)")


def opens_into(g, did, d, into):
    """The elt:opensInto edge, when 02a's side is one of the door's two sides. 02a sometimes names a zone the door
    doesn't touch (an "unresolved" door with no room still opening "outside"; Building C's D1025 into R71, not its R72
    or R91): left out and reported, not guessed. 4 doors in 27 cases on 2026-12-06."""
    if not into:
        return
    sides = {ids.space(r) for r in d["rooms"]} | ({ids.SITE} if d["cls"] in OUTSIDE else set())
    zone = ids.SITE if into == "outside" else ids.space(into)
    if zone in sides:
        g.edge(did, zone, "elt:opensInto")
    else:
        g.report("opensIntoNotAdjacent", element=did, why=f"02a: opens into {into}, which is not either side of it")
