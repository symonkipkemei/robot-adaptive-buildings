"""05 step 6, validate: the graph against the schema's rules (00_definition/access-graph-schema.jsonc, "rules").
A graph with an error is never written: errors are bugs in steps 1-5, not findings about the building (those are
`reported`).

    errors   a node that is neither a zone nor an element; an arc not between a zone and an element; an approach arc
             without its leave; a flat linked to anything but a front door; okCertain without ok; a result that
             contradicts another (roundTrip not in reach and return, roundTripCertain not in roundTrip)
    warnings none yet

    validate(graph_json) -> ([error], [warning])

Also runs alone on a written graph:

    python 06_validate.py "<case>"
"""

import json
import sys
from pathlib import Path

LAYERS = {"zone": {"site", "space", "flat"}, "element": {"door", "front", "stair", "ramp", "lift", "opening"}}


def validate(graph):
    errors, warnings = [], []
    node = {n["id"]: n for n in graph["nodes"]}
    for n in graph["nodes"]:
        if n["type"] not in LAYERS.get(n["layer"], ()):
            errors.append(f"node {n['id']}: type {n['type']} is not a {n['layer']}")
        for t, u in n.get("use", {}).items():
            if u["okCertain"] and not u["ok"]:
                errors.append(f"node {n['id']} {t}: okCertain without ok")
    arcs = {(a["tail"], a["head"]): a for a in graph["arcs"]}
    for (u, v), a in arcs.items():
        lu, lv = node[u]["layer"], node[v]["layer"]
        if {lu, lv} != {"zone", "element"}:
            errors.append(f"arc {a['id']}: joins {lu} to {lv}, not a zone and an element")
        if (a["role"] == "approach") != (lu == "zone"):
            errors.append(f"arc {a['id']}: role {a['role']} runs {lu} -> {lv}")
        if (v, u) not in arcs:
            errors.append(f"arc {a['id']}: no reverse arc")
        flat = u if node[u]["type"] == "flat" else v if node[v]["type"] == "flat" else None
        if flat and node[v if flat == u else u]["type"] != "front":
            errors.append(f"arc {a['id']}: flat {flat} linked to a {node[v if flat == u else u]['type']}, not a front door")
        for t, use in a.get("use", {}).items():
            if use["okCertain"] and not use["ok"]:
                errors.append(f"arc {a['id']} {t}: okCertain without ok")
    for t, r in graph["results"].items():
        if set(r["roundTrip"]) != set(r["reach"]) & set(r["return"]):
            errors.append(f"results {t}: roundTrip is not reach and return")
        if not set(r["roundTripCertain"]) <= set(r["roundTrip"]):
            errors.append(f"results {t}: roundTripCertain not within roundTrip")
        if set(r["oneWay"]) != set(r["reach"]) - set(r["return"]):
            errors.append(f"results {t}: oneWay is not reach less return")
    return errors, warnings


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from _lib_.inputs import GRAPH_FILE, OUTPUTS
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    path = OUTPUTS / sys.argv[1] / GRAPH_FILE
    if not path.exists():
        sys.exit(f"{path} not found: run access_graph_service.py \"{sys.argv[1]}\" first.")
    errs, warns = validate(json.loads(path.read_text()))
    print(f"{len(errs)} errors, {len(warns)} warnings")
    for e in errs[:20]:
        print("  ", e)
    sys.exit(1 if errs else 0)
