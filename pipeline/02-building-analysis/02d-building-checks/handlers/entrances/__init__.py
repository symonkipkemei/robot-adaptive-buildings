"""2.3 Entrances and access: the building entrance, access control, and each unit's entrance. One handler per feature, in catalogue order."""

from handlers.entrances import (
    access_control_handler,
    locked_door_handler,
    unit_door_space_handler,
)

CHECKS = [m.CHECK for m in (
    access_control_handler,
    locked_door_handler,
    unit_door_space_handler,
)]
