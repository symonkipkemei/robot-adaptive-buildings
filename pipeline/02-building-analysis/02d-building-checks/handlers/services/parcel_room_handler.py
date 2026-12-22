"""V1 Parcel room, lockers, mailroom.

Lockers give a drop-off when doors are unreachable. Recognised by: A room used for parcels, lockers or mail.
"""

import re

from handlers.base import Check, Need
from handlers.services.common import presence


PARCEL = re.compile(r"mail|parcel|package|locker|post", re.I)


NEEDS = (
    Need("room.name", "05", "room names: generated 'Room' and 'Recovered' don't count"),
)


CHECK = Check("V1", presence(PARCEL, "parcel rooms, lockers or mailrooms", "provide a parcel room or lockers by the entrance"), needs=NEEDS)
