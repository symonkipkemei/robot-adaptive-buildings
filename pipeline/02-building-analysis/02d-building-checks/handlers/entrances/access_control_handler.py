"""E2 Access control: card readers, intercoms, fobs.

Robots need credentials to get through controlled doors. Recognised by: Every door or gate with a reader or intercom.
"""

from handlers.base import Need, operational


NEEDS = (
    Need("door.access_control", "operator", "which doors have readers, intercoms or fobs"),
)


CHECK = operational("E2", NEEDS)
