"""F4 Dark floors, gratings and floor drains.

Dark floors and gratings look like holes to sensors. Recognised by: Dark finishes, gratings and drains in floors on a route.
"""

import re

from handlers.base import Check, Need, recorded


DRAIN = re.compile(r"drain|grat|gully|trench", re.I)


def evaluate(rule, ctx):
    items = [dict(id=f"#{e.id()}", storey=None, name=e.Name or "")
             for e in ctx.by_type("IfcFlowTerminal", "IfcWasteTerminal", "IfcSanitaryTerminal") if DRAIN.search(e.Name or "")]
    return recorded(items, lambda i: i["name"], "floor drains or gratings",
                    ["dark floor finishes: material colours aren't read"])


NEEDS = (
    Need("flow_terminal", "ifc", "drains and gratings by name", required=False),
    Need("floor.colour", "survey", "dark floor finishes", required=False),
)


CHECK = Check("F4", evaluate, needs=NEEDS)
