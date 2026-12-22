"""elt:Ramp: slope, rise, width; elt:lowerStorey and elt:upperStorey, adjacent to the space each end lands in, like a stair (ontology-schema.jsonc).

Empty until 02 supplies them: reports that, so a graph never reads as having none.
"""


def add(b):
    b.graph.report("notRead", element="elt:Ramp", why="no step reads ramps yet (02a)")
