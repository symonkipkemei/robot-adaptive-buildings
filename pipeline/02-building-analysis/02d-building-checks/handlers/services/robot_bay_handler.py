"""V2 Robot standby and charging space.

Robots need somewhere to wait and recharge. Recognised by: A room or alcove kept for robots to wait and charge.
"""

import re

from handlers.base import Check, Need
from handlers.services.common import presence


ROBOT_BAY = re.compile(r"robot|charg|standby|dock", re.I)


NEEDS = (
    Need("room.name", "05", "room names: generated 'Room' and 'Recovered' don't count"),
)


CHECK = Check("V2", presence(ROBOT_BAY, "robot standby or charging spaces", "provide a robot standby and charging bay with a socket"), needs=NEEDS)
