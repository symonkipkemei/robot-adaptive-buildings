"""Groups rooms by what connects them. Common spaces cut the building apart, and a group that a door leads into, from a
common space or straight from the street, is a zone: a flat, a shop, any unit whose rooms connect (user, 2026-11-15).

A group with no such door stays unassigned: it's part of some zone, but this evidence can't say which.
"""

from utils import room_joins

METHOD = "room-connectivity"


def groups(rooms, joins):
    """The connected groups of rooms; a join only counts between rooms in the list."""
    links = {room: set() for room in rooms}
    for join in joins:
        members = join & links.keys()
        for room in members:
            links[room] |= members - {room}
    found, seen = [], set()
    for start in rooms:
        if start not in seen:
            group, to_visit = set(), [start]
            while to_visit:
                room = to_visit.pop()
                if room not in group:
                    group.add(room)
                    to_visit += links[room]
            seen |= group
            found.append(group)
    return found


def front_door(door, common, group):
    """A way into the group from a common space, or straight from outside (a shop's street door)."""
    inside = set(door["rooms"]) & group
    return door["cls"] != "not passable" and inside and (set(door["rooms"]) & common or door["cls"] in ("entrance", "fire escape"))


def assign(evidence, common, unassigned):
    """[{"rooms", "front_doors", "method"}], one per zone found among the unassigned rooms."""
    zones = []
    for group in groups(unassigned, room_joins.find(evidence, common)):
        front_doors = sorted(door["id"] for door in evidence.doors if front_door(door, common, group))
        if front_doors:
            zones.append({"rooms": group, "front_doors": front_doors, "method": METHOD})
    return zones
