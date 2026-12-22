"""W2 Mirrors and reflective walls.

Mirrors show sensors phantom spaces that are not there. Recognised by: Mirrors and reflective wall finishes along a route.
"""

import re

from handlers.base import Check, Need, recorded


MIRROR = re.compile(r"mirror", re.I)


def evaluate(rule, ctx):
    names = [(f"#{e.id()}", e.Name or "") for e in ctx.by_type("IfcFurnishingElement", "IfcFlowTerminal", "IfcCovering",
                                                                "IfcBuildingElementProxy")]
    items = [dict(id=i, storey=None, name=n) for i, n in names if MIRROR.search(n)]
    return recorded(items, lambda i: i["name"], "mirrors", ["reflective wall finishes: materials aren't read"])


NEEDS = (
    Need("furniture", "ifc", "furnishings, terminals and coverings named as mirrors", required=False),
)


CHECK = Check("W2", evaluate, needs=NEEDS)
