"""D7 Door closing time (s).

Fast-closing doors shut on a robot mid-passage. Recognised by: Every door with a closer on a route.
"""

from handlers.base import Need, operational


NEEDS = (
    Need("door.closing_time", "survey", "seconds from 90° to 12° per door with a closer (stopwatch)"),
)


CHECK = operational("D7", NEEDS)
