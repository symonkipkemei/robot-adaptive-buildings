"""Node ids of the v5 graph, in one place: unique within a building, readable, and the same in every step.

    site, building, storey/Level 1, space/R30, zone/F1, zone/common, door/D1021, stair/#501,
    check/D2/D1023/C2/from/R3; the T-Box's robotType/C2 and feature/D2.

The RDF export turns each into an IRI under the building's namespace (06_export.py), so changing one here changes the
building's IRIs: don't, without a reason recorded.
"""

SITE = "site"
BUILDING = "building"
COMMON = "zone/common"


def storey(name):
    return f"storey/{name}"


def space(ref):
    return f"space/{ref}"


def zone(ref):
    return f"zone/{ref}"


def door(ref):
    return f"door/{ref}"


def stair(ref):
    return f"stair/{ref}"


def robot_type(class_id):
    """robotType/C1 for 00's robot.c1 (or for C1)."""
    return f"robotType/{class_id.split('.')[-1].upper()}"


def feature(fid):
    return f"feature/{fid}"


def ref(node_id):
    """The bare reference in a node id: R30 for space/R30, #501 for stair/#501."""
    return node_id.split("/", 1)[1]


def check(fid, target, cls, side=None):
    """check/D2/D1023/C2, and /from/R3 when the check is judged from one side (a directional feature)."""
    return f"check/{fid}/{ref(target)}/{ref(robot_type(cls))}" + (f"/from/{ref(side)}" if side else "")
