"""03 step 6, export: write a v5 graph (or the T-Box) as RDF Turtle, the LPG prototype's export (ontology-structure.md §6).

One loop, as the ontology promised: each node becomes `<iri> a <type>`, each attribute a literal triple, each edge a
triple. BOT terms are BOT's own (https://w3id.org/bot#); `elt:` and `rr:` are ours. Attributes have no BOT term, so
an attribute of a bot: node is written with rr: (rr:area), of an elt: node with elt: (elt:clearWidth).

    knowledge-graph.v5.json  ─>  knowledge-graph.v5.ttl
    tbox.json                ─>  tbox.ttl
"""

import hashlib
import json
from urllib.parse import quote

from rdflib import RDF, XSD, Graph, Literal, Namespace, URIRef

# Placeholders until the namespaces are chosen (ontology TODO, "choose the rr: and building namespaces"): example.org
# is reserved for exactly this, and no client or project name goes in an IRI.
BASE = "https://example.org/robot-readiness/"
BOT = Namespace("https://w3id.org/bot#")
PREFIXES = {"bot": BOT, "elt": Namespace(BASE + "elt#"), "rr": Namespace(BASE + "rr#")}
TBOX = Namespace(BASE + "tbox/")


def building_ns(case):
    """The building's namespace: a hash of the case name, so the IRI carries no client or project name."""
    return Namespace(f"{BASE}building/{hashlib.sha1(case.encode()).hexdigest()[:10]}/")


def term(curie):
    """The IRI for bot:Space, elt:clearWidth, rr:Check."""
    prefix, name = curie.split(":", 1)
    return PREFIXES[prefix][name]


def literal(v):
    if isinstance(v, bool):
        return Literal(v, datatype=XSD.boolean)
    if isinstance(v, int):
        return Literal(v, datatype=XSD.integer)
    if isinstance(v, float):
        return Literal(v, datatype=XSD.double)
    if isinstance(v, dict):                  # rr:RobotType.sources: kept whole, as JSON
        return Literal(json.dumps(v, ensure_ascii=False))
    return Literal(v)


def to_rdf(graph, case=None):
    """An rdflib Graph for a building graph (case given) or the T-Box (case None)."""
    ns = building_ns(case) if case else TBOX
    g = Graph()
    for p, n in PREFIXES.items():
        g.bind(p, n)
    g.bind("bld" if case else "tbox", ns)
    g.bind("tbox", TBOX)

    def iri(nid):
        # T-Box ids (robotType/C1, feature/D2) resolve in the T-Box from any graph.
        base = TBOX if nid.split("/")[0] in ("robotType", "feature") else ns
        return URIRef(base + quote(nid, safe="/"))

    for n in graph["nodes"]:
        s = iri(n["id"])
        g.add((s, RDF.type, term(n["type"])))
        attr_prefix = "rr" if n["type"].startswith("bot:") else n["type"].split(":")[0]
        for a, v in n.items():
            if a in ("id", "type"):
                continue
            for x in v if isinstance(v, list) else [v]:
                g.add((s, PREFIXES[attr_prefix][a], literal(x)))
    for e in graph["edges"]:
        g.add((iri(e["source"]), term(e["type"]), iri(e["target"])))
    return g


def write(graph, path, case=None):
    """Write the graph's Turtle to path; returns the number of triples."""
    g = to_rdf(graph, case)
    g.serialize(destination=str(path), format="turtle")
    return len(g)
