"""Which rooms connect without leaving a flat: by a door, or with no wall between them. Each join is a set of rooms."""

from itertools import combinations

from shapely.geometry import Point

# Rooms closer than this have no wall between them, only a room separation line. Walls here are at
# least 100 mm, and a separation line leaves no gap at all.
NO_WALL_GAP = 0.02            # m
# ... and they have to share at least this much edge, so rooms touching at a corner don't join.
MIN_SHARED_EDGE = 0.5         # m
# A cupboard door often reaches only the cupboard, since 05 joins rooms within 0.3 m of a door. It joins
# the nearest other room within this distance. On Building C, anything from 0.8 to 1.5 m gives the same groups.
CUPBOARD_DOOR_REACH = 1.0     # m


def through_doors(evidence):
    """Every door or door boundary touching two or more rooms."""
    return [set(door["rooms"]) for door in evidence.doors if len(door["rooms"]) >= 2] + [
        rooms for rooms in evidence.door_boundaries if len(rooms) >= 2]


def without_walls(evidence):
    """Rooms on one storey that touch along an edge."""
    joins = []
    for a, b in combinations(evidence.rooms, 2):
        if evidence.rooms[a]["storey"] != evidence.rooms[b]["storey"]:
            continue
        first, second = evidence.footprints[a], evidence.footprints[b]
        if first.distance(second) <= NO_WALL_GAP:
            shared = first.buffer(NO_WALL_GAP).intersection(second.buffer(NO_WALL_GAP)).length / 2
            if shared >= MIN_SHARED_EDGE:
                joins.append({a, b})
    return joins


def through_cupboard_doors(evidence, common):
    """Each cupboard door's room, and the nearest room outside it. Never a common space, or a flat would join the hall."""
    joins = []
    for door in evidence.doors:
        if door["cls"] != "cupboard" or len(door["rooms"]) != 1:
            continue
        room, position = door["rooms"][0], Point(door["x"], door["y"])
        nearby = [(evidence.footprints[other].distance(position), other) for other in evidence.rooms
                  if other != room and other not in common and evidence.rooms[other]["storey"] == door["storey"]]
        if nearby and min(nearby)[0] <= CUPBOARD_DOOR_REACH:
            joins.append({room, min(nearby)[1]})
    return joins


def find(evidence, common):
    return through_doors(evidence) + without_walls(evidence) + through_cupboard_doors(evidence, common)
