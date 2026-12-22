"""L8 Buttons: lift call, door openers, height and position.

Robots without arms cannot press buttons. Recognised by: Every lift call panel and door-opener button.
"""

from handlers.base import Need, operational


NEEDS = (
    Need("lift.buttons", "survey", "call panel height and position at each landing"),
)


CHECK = operational("L8", NEEDS)
