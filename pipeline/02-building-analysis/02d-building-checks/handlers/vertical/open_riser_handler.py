"""S5 Open risers and nosing.

Open risers and nosings catch feet and confuse sensors. Recognised by: Every flight with open risers or projecting nosings.
"""

import re

from handlers.base import Check, Finding, Need, grade_ability

OPEN = re.compile(r"open|no riser", re.I)
from handlers.vertical.common import no_stairs


def riser_kinds(ctx):
    """{flight id: "closed" | "open" | "mixed" | None}: 02a's risers, read from the geometry, per flight."""
    out = {}
    for st in (ctx.elements or {}).get("stairs", []):
        for r in st["runs"]:
            for e in r["elements"]:
                kinds = {out.get(e), r.get("risers")} - {None}
                out[e] = None if not kinds else kinds.pop() if len(kinds) == 1 else "mixed"
    return out


def evaluate(rule, ctx):
    """Each flight: open or closed risers, from 02a's geometry (the gap between two treads covered by a riser, or only
    by the tread's own thickness; no IFC property records them). A flight with any open riser has open risers. Against
    each climbing class's ability: open risers are untested ("slatted stairs tended to trip up policies", Siekmann et
    al. 2021; Spot finds them "difficult to make out"); a flight whose risers 02a couldn't read is untested too."""
    kinds = riser_kinds(ctx)
    label = lambda f: {"closed": "closed risers", "open": "open risers", "mixed": "open risers"}.get(kinds.get(f["id"]), "risers not read")
    res = grade_ability(rule, ctx, ctx.flights, label, "flight")
    for f in ctx.flights:
        if OPEN.search(f["name"]) and kinds.get(f["id"]) == "closed":
            res.findings.append(Finding("the name says open risers; the geometry shows closed", f["id"], f.get("storey"),
                                        "closed risers", verdict="info"))
        if kinds.get(f["id"]) == "mixed":
            res.findings.append(Finding("some risers open, some closed: judged as open", f["id"], f.get("storey"),
                                        "mixed risers", verdict="info"))
    return res

NEEDS = (
    Need("stair_flight", "ifc", "IfcStairFlight bodies"),
    Need("stair.class", "06a", "each run's risers, open or closed, from the geometry", required=False),
)


CHECK = Check("S5", evaluate, needs=NEEDS, not_applicable=no_stairs)
