"""L5 Gap between landing and car (mm).

A wide gap can trap small wheels. Recognised by: Every lift landing.
"""

from handlers.vertical.common import no_lift
from handlers.base import Need, operational


NEEDS = (
    Need("lift.landing_gap", "survey", "gap between car and landing at each stop, mm"),
)


CHECK = operational("L5", NEEDS, not_applicable=no_lift)
