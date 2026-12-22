"""03 step 3, elements: the elt: things a robot meets, one file per kind, each adding its nodes and edges to the graph.

    doors.py      elt:Door      (02a)
    openings.py   elt:Opening   (not read yet)
    stairs.py     elt:Stair     (02a)
    ramps.py      elt:Ramp      (not read yet)
    lifts.py      elt:Lift      (not read yet)

To add an element kind: a file with add(build), its term in 00_ontology/ontology-schema.jsonc, and its name in KINDS.
Doors come first: a stair's or a lift's links may name a door; stairs leave their parts for 04's checks.

    add(build)   every kind, in KINDS order
"""

from importlib import import_module

KINDS = ("doors", "openings", "stairs", "ramps", "lifts")


def add(b):
    for kind in KINDS:
        import_module(f"{__name__}.{kind}").add(b)
