"""The navigation graph's file format, shared by the substeps that add to it (04a build, 04c connect).

    nodes  [x, y, z, storey, kind, group], then room and door from 04b label
    links  [a, b, length, kind, clearance, rise], then door (04c's 03_doors) and lift (04c's 05_lifts)

Graph(nodes, edges) adds to the two lists in place, so a step can grow a graph loaded from JSON. Coordinates, lengths,
clearances and rises are rounded to 0.1 mm; a rise is stored without its sign (04d notebook 01_limits, direction).
Every node and link kind, field and graph field, with an example: navigation-graph-schema.jsonc.
"""

import math
from pathlib import PurePath

DIGITS = 4               # decimals every coordinate, length, clearance and rise is rounded to: 0.1 mm


def k_arg(argv):
    """(k, the other arguments) from a command line: k the --k=N given (04a's rows across a space), or None."""
    k = next((int(a.split("=", 1)[1]) for a in argv if a.startswith("--k=")), None)
    return k, [a for a in argv if not a.startswith("--")]


def k_file(name, k):
    """The file a run at k writes and reads: building.json as it is with no --k, building-k16.json at --k=16, so a
    graph built at another k sits beside the default and never over it, through 04a to 04d."""
    p = PurePath(name)
    return name if k is None else f"{p.stem}-k{k}{p.suffix}"


class Graph:
    """Nodes and links, built up in place: node(...) and edge(...) append and return nothing else."""

    def __init__(self, nodes=None, edges=None):
        self.nodes = [] if nodes is None else nodes
        self.edges = [] if edges is None else edges

    def node(self, x, y, z, storey, kind, group="", *labels):
        """Appends a node (labels: 04b's room and door, once the graph has them); returns its id."""
        self.nodes.append([round(x, DIGITS), round(y, DIGITS), round(z, DIGITS), storey, kind, group, *labels])
        return len(self.nodes) - 1

    def edge(self, a, b, kind, clearance, rise=0.0):
        """Appends a link from a to b, its length measured in 3D."""
        length = math.dist(self.nodes[a][:3], self.nodes[b][:3])
        self.edges.append([a, b, round(length, DIGITS), kind, round(clearance, DIGITS), round(abs(rise), DIGITS)])
