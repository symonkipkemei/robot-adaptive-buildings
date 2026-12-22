"""The access graph being built: a networkx DiGraph, what was reported and what was left out of scope, and its JSON.

Nodes and arcs hold their attributes on the DiGraph (layer, type, use per robot type, ...); results per robot type sit
beside it. as_json() is the one writer of the file's shape (00_definition/access-graph-schema.jsonc).
"""

from collections import Counter
from dataclasses import dataclass, field

import networkx as nx


@dataclass
class Build:
    inputs: object                                        # _lib_.inputs.Inputs
    g: nx.DiGraph = field(default_factory=nx.DiGraph)
    reported: list = field(default_factory=list)          # [{kind, element?, space?, why}]
    out_of_scope: Counter = field(default_factory=Counter)
    results: dict = field(default_factory=dict)           # robot type -> {reach, return, ...}
    metres: dict = field(default_factory=dict)            # robot type -> {front door: metres from the street} (step 4)

    @property
    def types(self):
        return sorted(self.inputs.robot_types)

    def report(self, kind, why, element=None, space=None):
        self.reported.append({k: v for k, v in dict(kind=kind, element=element, space=space, why=why).items() if v})

    def zones(self, of_type=None):
        return [x for x, d in self.g.nodes(data=True) if d["layer"] == "zone" and of_type in (None, d["type"])]

    def elements(self):
        return [x for x, d in self.g.nodes(data=True) if d["layer"] == "element"]

    def as_json(self):
        g = self.g
        return dict(
            case=self.inputs.case, version="v4", ontologyVersion=self.inputs.kg.get("ontologyVersion"),
            robotTypes=self.types,
            counts=dict(nodes=dict(Counter(d["type"] for _, d in g.nodes(data=True))), arcs=g.number_of_edges(),
                        outOfScope=dict(self.out_of_scope)),
            nodes=[dict(id=x, **d) for x, d in g.nodes(data=True)],
            arcs=[dict(id=f"{u}>{v}", tail=u, head=v, **d) for u, v, d in g.edges(data=True)],
            results=self.results, reported=self.reported)
