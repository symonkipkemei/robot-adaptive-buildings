"""03 step 5, validate: check a v5 graph against the ontology. 00_ontology/ontology-schema.jsonc is the one source
of the terms.

Read from the schema, so they can't drift from it: each node's type and attributes (inherited through `is_a`), each
attribute's kind (string, number, integer, boolean, list, object, or a list of values), each edge's type and the
types at its two ends, and that edges carry only their type. The schema's `rules` are prose; the ones a graph can
break are coded below, each quoting its rule.

Errors are gates: the graph contradicts the ontology. Warnings name a known gap in the inputs (a TODO), not a
fault of this step; they are counted, not failed.

    python 05_validate.py                                          # every case built
    python 05_validate.py "Building A"  # one case
"""

import json
import re
import sys
from collections import Counter, defaultdict

from _lib_.inputs import OUTPUTS, SCHEMA

GRAPH = "knowledge-graph.v5.json"
TBOX = "tbox.json"
NODE_KEYS = {"id", "type"}          # every node has these besides its attributes
EDGE_KEYS = {"source", "target", "type"}


def schema():
    """The parsed ontology schema: JSONC with // comments and trailing commas removed."""
    text = SCHEMA.read_text()
    text = re.sub(r'("(?:\\.|[^"\\])*")|//[^\n]*', lambda m: m.group(1) or "", text)
    return json.loads(re.sub(r",(\s*[}\]])", r"\1", text))


def kind_check(spec):
    """A function value -> bool for one attribute spec: "number (m)", "Pass | Fail | Unknown", "list of string"…"""
    base = spec.split(" (")[0].strip()
    if "|" in base and base not in ("number", "string"):
        values = {v.strip() for v in base.split("|")}
        if "…" in values:                     # an open list: the values named are examples
            return lambda v: isinstance(v, str)
        return lambda v: v in values
    return {
        "string": lambda v: isinstance(v, str),
        "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
        "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
        "boolean": lambda v: isinstance(v, bool),
        "object": lambda v: isinstance(v, dict),
        "any": lambda v: True,
    }.get(base, lambda v: isinstance(v, list) if base.startswith("list") else False)


def terms(s):
    """({node type: {attribute: (spec, check)}}, {edge type: (source types, target types, required)})."""
    nodes = {}
    for t, d in s["nodes"].items():
        attrs = dict(d.get("attributes", {}))
        parent = d.get("is_a")
        while parent:
            attrs = {**s["nodes"][parent].get("attributes", {}), **attrs}
            parent = s["nodes"][parent].get("is_a")
        nodes[t] = {a: (spec, kind_check(spec)) for a, spec in attrs.items()}
    edges = {}
    for t, spec in s["edges"].items():
        ends, required = spec.replace("(required)", "").strip(), "(required)" in spec
        src, dst = (side.split("|") for side in ends.split("→"))
        edges[t] = ({x.strip() for x in src}, {x.strip() for x in dst}, required)
    return nodes, edges


def subtypes(s):
    """{type: {itself and every type that is_a it}}, so an edge to bot:Element accepts an elt:Door."""
    out = defaultdict(set)
    for t, d in s["nodes"].items():
        out[t].add(t)
        parent = d.get("is_a")
        while parent:
            out[parent].add(t)
            parent = s["nodes"][parent].get("is_a")
    return out


def validate(graph, tbox):
    """([error], [warning]) for one building graph, read with the T-Box its checks point at."""
    s = schema()
    node_terms, edge_terms = terms(s)
    sub = subtypes(s)
    nodes = {n["id"]: n for n in tbox["nodes"] + graph["nodes"]}
    errors, warnings = [], []

    for n in graph["nodes"] + tbox["nodes"]:
        t = n.get("type")
        if t not in node_terms:
            errors.append(f"{n['id']}: no node type {t} in the ontology")
            continue
        for a, v in n.items():
            if a in NODE_KEYS:
                continue
            if a not in node_terms[t]:
                errors.append(f"{n['id']}: {t} has no attribute {a}")
            elif v is None:
                errors.append(f"{n['id']}.{a} is null: unknown means missing, leave it out")
            elif not node_terms[t][a][1](v):
                errors.append(f"{n['id']}.{a} = {v!r} is not {node_terms[t][a][0]}")

    out = defaultdict(lambda: defaultdict(list))     # node -> edge type -> [target]
    into = defaultdict(lambda: defaultdict(list))    # node -> edge type -> [source]
    for e in graph["edges"]:
        if set(e) != EDGE_KEYS:
            errors.append(f"edge {e}: an edge carries only source, target and type")
        t = e.get("type")
        if t not in edge_terms:
            errors.append(f"edge {e['source']} -{t}-> {e['target']}: no edge type {t} in the ontology")
            continue
        src, dst, _ = edge_terms[t]
        a, b = nodes.get(e["source"]), nodes.get(e["target"])
        if a is None or b is None:
            errors.append(f"edge {e['source']} -{t}-> {e['target']}: an end is no node")
            continue
        if not any(a["type"] in sub[x] for x in src) or not any(b["type"] in sub[x] for x in dst):
            errors.append(f"edge {e['source']} -{t}-> {e['target']}: {a['type']} → {b['type']} is not {' | '.join(src)} → {' | '.join(dst)}")
        out[e["source"]][t].append(e["target"])
        into[e["target"]][t].append(e["source"])

    errors += rules(graph, nodes, out, into, edge_terms, warnings)
    return errors, warnings


def rules(graph, nodes, out, into, edge_terms, warnings):
    """[error] for the schema's rules a graph can break; known gaps in the inputs go to warnings instead."""
    errors = []
    checks = [n for n in graph["nodes"] if n["type"] == "rr:Check"]
    for c in checks:
        o = out[c["id"]]
        for t, (src, _, required) in edge_terms.items():
            if required and "rr:Check" in src and len(o[t]) != 1:
                errors.append(f"{c['id']}: {len(o[t])} {t} edges, needs exactly 1")
        # "a check has at least one of the edges rr:element and rr:space"
        if not o["rr:element"] and not o["rr:space"]:
            errors.append(f"{c['id']}: neither rr:element nor rr:space")
        # "rr:approachedFrom is present exactly when the check's feature is directional"
        feature = nodes.get((o["rr:feature"] or [None])[0], {})
        if o["rr:approachedFrom"] and not feature.get("directional"):
            errors.append(f"{c['id']}: rr:approachedFrom on a non-directional feature")
        # "elt:opensInto, elt:accessFrom and rr:approachedFrom point at a zone adjacent to the door"
        for el in o["rr:element"]:
            for side in o["rr:approachedFrom"]:
                if side not in into[el]["bot:adjacentElement"]:
                    errors.append(f"{c['id']}: approached from {side}, which is not adjacent to {el}")
    # Known gap, not a fault: 02d judges these directional features once per element (graph's reported, sideNotJudged).
    missing = Counter(nodes[out[c["id"]]["rr:feature"][0]]["id"] for c in checks
                      if not out[c["id"]]["rr:approachedFrom"]
                      and nodes.get(out[c["id"]]["rr:feature"][0], {}).get("directional"))
    for f, n in sorted(missing.items()):
        warnings.append(f"{f}: {n} checks with no rr:approachedFrom (02d doesn't judge it per side yet)")

    for n in graph["nodes"]:
        o = out[n["id"]]
        if n["type"] == "elt:Door":
            for t in ("elt:opensInto", "elt:accessFrom"):
                for z in o[t]:
                    if z not in into[n["id"]]["bot:adjacentElement"]:
                        errors.append(f"{n['id']}: {t} {z}, which is not adjacent to it")
            # "a door has no elt:accessFrom when access is Free"
            if n.get("access") == "Free" and o["elt:accessFrom"]:
                errors.append(f"{n['id']}: access Free with an elt:accessFrom")
        if n["type"] in ("elt:Stair", "elt:Ramp"):
            # "it is bot:adjacentElement of exactly two spaces: the one its foot lands in ... and the one its head lands in"
            for t in ("elt:lowerStorey", "elt:upperStorey"):
                if len(o[t]) != 1:
                    errors.append(f"{n['id']}: {len(o[t])} {t} edges, needs exactly 1")
            ends = into[n["id"]]["bot:adjacentElement"]
            if len(ends) > 2:
                errors.append(f"{n['id']}: adjacent to {len(ends)} spaces, a stair lands in one per end")
        # "only an opening with sill 0 is one"
        if n["type"] == "elt:Opening" and n.get("sill", 0) != 0:
            errors.append(f"{n['id']}: sill {n['sill']} m: a hatch or niche, not an opening")
    return errors


def main():
    tbox = json.loads((OUTPUTS / TBOX).read_text()) if (OUTPUTS / TBOX).exists() else None
    if tbox is None:
        sys.exit(f"{OUTPUTS / TBOX} not found: run knowledge_graph_service.py first.")
    todo = sys.argv[1:] or sorted(p.name for p in OUTPUTS.iterdir() if (p / GRAPH).exists())
    bad = 0
    for case in todo:
        path = OUTPUTS / case / GRAPH
        if not path.exists():
            sys.exit(f"{path} not found: run knowledge_graph_service.py \"{case}\" first.")
        errors, warnings = validate(json.loads(path.read_text()), tbox)
        bad += bool(errors)
        print(f"{case}: {len(errors)} errors, {len(warnings)} warnings")
        for m in errors[:20] + [f"warning: {w}" for w in warnings]:
            print(f"    {m}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
