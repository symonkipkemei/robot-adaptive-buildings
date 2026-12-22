"""Which rooms belong to no zone: circulation by shape, and the rooms stacked on a stair."""

# A room counts as stacked on a stair if they overlap by at least this share of the larger one.
# The larger one, so a living room above a small hall doesn't count. Building C's two landings overlap
# the halls below them by about 0.96, and nothing else overlaps them by more than a sliver.
STACKED_OVERLAP = 0.5


def stacked(evidence, room, other):
    """True if two rooms on different storeys occupy about the same place on plan."""
    if evidence.rooms[room]["storey"] == evidence.rooms[other]["storey"]:
        return False
    a, b = evidence.footprints[room], evidence.footprints[other]
    return a.intersection(b).area >= STACKED_OVERLAP * max(a.area, b.area)


def find(evidence):
    """The common rooms. Stacking climbs only from stair rooms (01's "stair"), and repeats from each room it finds.

    A room a street door opens into is not common by itself: on Building A's ground floor (2026-11-15) street doors
    open straight into a unit (R190, R197), and treating them as common cut that unit into four. A shared entrance
    hall or vestibule is circulation already (02b: Building C's halls, Building A's R195).

    Only a stair runs up through the floors. An entrance lobby doesn't: on Building A (2026-11-15), stacking from
    entrance rooms R190 and R192 made five flat rooms above them common (R65, R94, R122, R136, R146), which cut
    R136 and its closet R139 out of their flat. Corridors are left out too: 02b finds each storey's own by shape.
    """
    common = set(evidence.circulation)
    to_check = [room for room in evidence.rooms if evidence.rooms[room].get("stair")]
    common |= set(to_check)
    while to_check:
        room = to_check.pop()
        for other in evidence.rooms:
            if other not in common and stacked(evidence, room, other):
                common.add(other)
                to_check.append(other)
    return common | passages(evidence, common)


def passages(evidence, common):
    """Rooms that only join common rooms and the street: two doors or more, each to a common room or a building entrance,
    at least one to a common room. They are passed through, so they are common; repeated until none is added.

    The synthetic building's entrance lobby (between the vestibule and the corridor) and rear lobby (between the rear
    entrance and the corridor) were made flats, and the access graph (05), which never routes through a flat, then
    had no way in (2026-11-29). A balcony door is external but not an entrance, so a flat with one is never a passage."""
    found, more = set(), True
    while more:
        more = False
        for room in evidence.rooms:
            if room in common or room in found:
                continue
            doors = [d for d in evidence.doors if room in d["rooms"]]
            sides = [[r for r in d["rooms"] if r != room] for d in doors]
            ok = [d["cls"] in ("entrance", "fire escape") if not side else side[0] in common | found
                  for d, side in zip(doors, sides)]
            if len(doors) >= 2 and all(ok) and any(side and side[0] in common | found for side in sides):
                found.add(room)
                more = True
    return found
