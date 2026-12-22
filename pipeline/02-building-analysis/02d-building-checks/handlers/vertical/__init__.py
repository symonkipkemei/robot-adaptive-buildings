"""2.2 Vertical movement: stairs, ramps and slopes, lifts. One handler per feature, in catalogue order."""

from handlers.vertical import (
    stair_riser_handler,
    stair_tread_handler,
    stair_type_handler,
    stair_width_handler,
    open_riser_handler,
    winding_stair_handler,
    landing_door_handler,
    ramp_slope_handler,
    floor_slope_handler,
    lift_front_space_handler,
    lift_car_handler,
    lift_landing_gap_handler,
    lift_api_handler,
    lift_buttons_handler,
    lift_car_buttons_handler,
)

CHECKS = [m.CHECK for m in (
    stair_riser_handler,
    stair_tread_handler,
    stair_type_handler,
    stair_width_handler,
    open_riser_handler,
    winding_stair_handler,
    landing_door_handler,
    ramp_slope_handler,
    floor_slope_handler,
    lift_front_space_handler,
    lift_car_handler,
    lift_landing_gap_handler,
    lift_api_handler,
    lift_buttons_handler,
    lift_car_buttons_handler,
)]
