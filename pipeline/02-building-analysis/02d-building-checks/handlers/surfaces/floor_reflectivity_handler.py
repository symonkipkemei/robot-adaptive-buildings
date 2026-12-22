"""F3 Floor finish reflectivity.

Shiny floors confuse cameras and depth sensors. Recognised by: Every floor finish on a route.
"""

from handlers.base import Need, operational


NEEDS = (
    Need("floor.reflectivity", "survey", "gloss per floor finish"),
)


CHECK = operational("F3", NEEDS)
