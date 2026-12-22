"""2.5 Services: delivery facilities and building services. One handler per feature, in catalogue order."""

from handlers.services import (
    parcel_room_handler,
    robot_bay_handler,
    wireless_handler,
    positioning_handler,
    unit_number_handler,
    lighting_handler,
)

CHECKS = [m.CHECK for m in (
    parcel_room_handler,
    robot_bay_handler,
    wireless_handler,
    positioning_handler,
    unit_number_handler,
    lighting_handler,
)]
