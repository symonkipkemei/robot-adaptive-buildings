"""P1 Access route width (m).

Route width decides which robot sizes can pass. Recognised by: The narrowest section of each circulation space (02b's
circulation, 02c's common rooms), after furniture: the width at which it pinches in two, or a narrow stretch holds a
tenth of it.

A width on the building alone (user, 2026-11-15): each circulation space's outline, its narrowest section, against each
class's limit (00: width + 2 margins). How wide a corridor is as people use it, and passing or waiting in it, are
dynamic (I2, I3: O3's N3 and N4); which route a class takes is step 11's.
"""

from handlers.base import Check, Need, grade
from handlers.horizontal.common import corridor_widths


def evaluate(rule, ctx):
    return grade(rule, ctx, corridor_widths(ctx), lambda i: i["width"], "narrowest section")


NEEDS = (
    Need("room.footprint", "05", "IfcSpace footprints"),
    Need("room.shape", "06b", "circulation by shape"),
    Need("furniture", "ifc", "IfcFurnishingElement bodies: obstacles on the floor", required=False),
    Need("robot.width", "00", "body width + 0.05 m a side"),
)


CHECK = Check("P1", evaluate, needs=NEEDS)
