"""2.4 Surfaces and finishes: floors, and glazing, mirrors and featureless walls. One handler per feature, in catalogue order."""

from handlers.surfaces import (
    floor_friction_handler,
    floor_joint_handler,
    floor_reflectivity_handler,
    floor_drain_handler,
    floor_transition_handler,
    glazing_handler,
    mirror_handler,
)

CHECKS = [m.CHECK for m in (
    floor_friction_handler,
    floor_joint_handler,
    floor_reflectivity_handler,
    floor_drain_handler,
    floor_transition_handler,
    glazing_handler,
    mirror_handler,
)]
