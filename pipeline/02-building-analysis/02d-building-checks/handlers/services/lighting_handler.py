"""V6 Lighting level.

Cameras need enough light to see the route. Recognised by: Light level along each route.
"""

from handlers.base import Need, operational


NEEDS = (
    Need("route.light_level", "survey", "lux along the routes"),
)


CHECK = operational("V6", NEEDS)
