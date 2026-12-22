"""D6 Door opening force (N).

Heavy doors exceed what a robot can push. Recognised by: Every manual door on a route.

O2's rule: opening force ≤ the class's push_force, for classes with an arm only (C3: ADA's 22.2 N, inherited). The
force per door is survey data, never in a model, so this stays BLOCKED until a survey supplies it; then it is graded
like any measure.
"""

from handlers.base import Need, operational


NEEDS = (
    Need("door.opening_force", "survey", "force to open each manual door, N (push-pull gauge)"),
    Need("robot.push_force", "00", "the force a class with an arm pushes a door with; C3 inherits ADA's 22.2 N", required=False),
)


CHECK = operational("D6", NEEDS)
