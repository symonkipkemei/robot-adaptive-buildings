"""L7 Lift with an API (share of lifts).

A connected lift lets a robot ride without buttons. Recognised by: Every lift with an interface a robot can call.
"""

from handlers.vertical.common import no_lift
from handlers.base import Need, operational


NEEDS = (
    Need("lift.api", "operator", "whether and how a robot can call the lift (Otis, KONE, … APIs)"),
)


CHECK = operational("L7", NEEDS, not_applicable=no_lift)
