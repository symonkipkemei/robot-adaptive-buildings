"""The v5 graph as it is built, shared by the steps that add to it (02 spatial, 03 elements, 04 checks).

Nodes carry the data, edges only their type (ontology §"Nodes hold data, edges hold meaning"): node() drops an
attribute whose value is None ("unknown means missing"), and edge() takes no attributes at all. What a step can't
place is reported, never guessed: report() keeps it in the graph's `reported` list.

A Build holds one case's graph with its inputs and the lookups one step leaves for the next: the storeys' levels and
the rooms' footprints (02), the flat each front door belongs to (02, for 03's doors), and which stair each 02d part
reference belongs to (03's stairs, for 04's checks).
"""

from collections import Counter
from dataclasses import dataclass, field

from _lib_.inputs import CaseInputs


class Graph:
    """Nodes by id, edges in order, and what couldn't be placed."""

    def __init__(self):
        self.nodes, self.edges, self.reported, self.counts = {}, [], [], {}

    def node(self, nid, kind, **attrs):
        """Adds (or replaces) node nid of type kind; attributes that are None are left out. Returns nid."""
        self.nodes[nid] = dict(id=nid, type=kind, **{k: v for k, v in attrs.items() if v is not None})
        return nid

    def edge(self, source, target, kind):
        self.edges.append(dict(source=source, target=target, type=kind))

    def report(self, kind, **fields):
        """Something an input names that the graph leaves out, or can't decide: kept, with why."""
        self.reported.append(dict(kind=kind, **fields))

    def check_edges(self, case, known=()):
        """Raises RuntimeError when an edge names a node of neither this graph nor `known` (the T-Box's). A dangling
        edge means one input names an element another doesn't have (a stale 01 against a newer 02a): rerun from 01
        rather than dropping the edge."""
        ids = set(self.nodes) | set(known)
        dangling = [e for e in self.edges if e["source"] not in ids or e["target"] not in ids]
        if dangling:
            raise RuntimeError(f"{case}: {len(dangling)} edges name a missing node, first {dangling[0]}: "
                               f"the inputs are from different runs; rerun 01 onwards for this case")

    def as_json(self, case, sources):
        """{case, ontologyVersion, sources, counts, reported, nodes, edges}, in networkx's node-link form."""
        return dict(case=case, ontologyVersion="v5", sources=sources,
                    counts=dict(nodes=dict(Counter(n["type"] for n in self.nodes.values())),
                                edges=dict(Counter(e["type"] for e in self.edges)), **self.counts),
                    reported=self.reported, directed=True, multigraph=True, graph={},
                    nodes=list(self.nodes.values()), edges=self.edges)


@dataclass
class Build:
    """One case on its way through steps 02-04."""
    inputs: CaseInputs
    tbox: dict
    graph: Graph = field(default_factory=Graph)
    storeys: dict = field(default_factory=dict)      # storey name -> floor level, m (02)
    footprints: dict = field(default_factory=dict)   # room id -> (storey, footprint, floor z) (02)
    front_of: dict = field(default_factory=dict)     # door id -> its flat's zone node (02)
    part_of: dict = field(default_factory=dict)      # a stair's run or landing part (#503) -> its stair node (03)
    moved_side: dict = field(default_factory=dict)   # (door node, room node) -> the space part the door now opens on (03)

    @property
    def features(self):
        """{feature node id: rr:Feature node} from the T-Box."""
        return {n["id"]: n for n in self.tbox["nodes"] if n["type"] == "rr:Feature"}
