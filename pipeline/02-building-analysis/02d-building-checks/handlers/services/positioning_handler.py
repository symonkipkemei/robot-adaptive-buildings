"""V4 Positioning infrastructure (markers, beacons).

Markers and beacons help robots know where they are. Recognised by: Markers or beacons along each route.
"""

from handlers.base import Need, operational


NEEDS = (
    Need("route.beacons", "survey", "markers or beacons and their spacing"),
)


CHECK = operational("V4", NEEDS)
