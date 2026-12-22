"""2.1 Horizontal movement: doors, corridors, level changes within a floor, and the height above the floor. One handler per feature, in catalogue order."""

from handlers.horizontal import (
    door_width_handler,
    door_clear_space_handler,
    vestibule_handler,
    latch_clearance_handler,
    door_operation_handler,
    door_opening_force_handler,
    door_closing_time_handler,
    access_route_width_handler,
    turning_handler,
    threshold_handler,
    floor_step_handler,
    headroom_handler,
    door_height_handler,
)

CHECKS = [m.CHECK for m in (
    door_width_handler,
    door_clear_space_handler,
    vestibule_handler,
    latch_clearance_handler,
    door_operation_handler,
    door_opening_force_handler,
    door_closing_time_handler,
    access_route_width_handler,
    turning_handler,
    threshold_handler,
    floor_step_handler,
    headroom_handler,
    door_height_handler,
)]
