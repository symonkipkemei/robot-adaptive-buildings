"""V3 Wireless coverage.

Robots need network coverage to call lifts and doors. Recognised by: Wireless coverage along each route.
"""

from handlers.base import Need, operational


NEEDS = (
    Need("route.wireless", "survey", "signal strength along the routes (a Wi-Fi survey)"),
)


CHECK = operational("V3", NEEDS)
