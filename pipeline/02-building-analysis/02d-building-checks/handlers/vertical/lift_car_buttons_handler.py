"""L9 Lift car buttons and door openers: height and position.

Inside the car a robot must choose its floor. Recognised by: Every lift car's floor buttons and door-open button.
"""

from handlers.vertical.common import no_lift
from handlers.base import Need, operational


NEEDS = (
    Need("lift.car_buttons", "survey", "floor and door-open button height and position inside each car"),
)


CHECK = operational("L9", NEEDS, not_applicable=no_lift)
