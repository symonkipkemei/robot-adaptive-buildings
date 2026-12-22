"""F2 Grout and joint spacing (mm).

Wide joints catch small wheels and jolt payloads. Recognised by: Every tiled floor finish on a route.
"""

from handlers.base import Need, operational


NEEDS = (
    Need("floor.joint_width", "survey", "grout and joint widths, mm"),
)


CHECK = operational("F2", NEEDS)
