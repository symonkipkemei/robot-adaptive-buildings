"""F1 Floor friction.

Slippery floors make wheels slip and robots lose control. Recognised by: Every floor finish on a route.
"""

from handlers.base import Need, operational


NEEDS = (
    Need("floor.friction", "survey", "slip resistance per floor finish (pendulum test or data sheet)"),
)


CHECK = operational("F1", NEEDS)
