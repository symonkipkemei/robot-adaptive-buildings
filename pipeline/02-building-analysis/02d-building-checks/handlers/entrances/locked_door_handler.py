"""E3 Locked doors, including each building's front door.

A locked door stops a robot without access rights. Recognised by: Every door that is locked, including the building's front door.
"""

from handlers.base import Need, operational


NEEDS = (
    Need("door.locked", "operator", "which doors are locked, and when"),
)


CHECK = operational("E3", NEEDS)
