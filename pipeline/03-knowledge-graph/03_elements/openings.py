"""elt:Opening: a hole in a wall with no door in it, reaching the floor: width, height, sill; adjacent to the two zones it joins, like a door (ontology-schema.jsonc).

Empty until 02 supplies them: reports that, so a graph never reads as having none.
"""


def add(b):
    b.graph.report("notRead", element="elt:Opening", why="no step marks which doors are openings yet (02a: a door with no leaf)")
