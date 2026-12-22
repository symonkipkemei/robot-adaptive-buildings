"""elt:Lift: car size, landing gap, buttons, API; elt:servesStorey per stop and elt:landingDoor per landing (ontology-schema.jsonc).

Empty until 02 supplies them: reports that, so a graph never reads as having none.
"""


def add(b):
    b.graph.report("notRead", element="elt:Lift", why="no step reads lifts yet (02a)")
