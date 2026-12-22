"""V5 Unit door identifiable on site.

A robot that arrives with only an address finds the door by reading it: a legible unit number at each front door,
on the latch side, in the band its camera sees. Recognised by: each unit's front door, by a site survey.

A robot given the building's graph already knows which door is whose and where (05's front doors): for it the sign
tests nothing. So V5 applies only to a class that finds its destination by signs (00's `finds_destination`); with
every class finding it by map, as the simulated fleet does, it is N/A. The model can't stand in: IfcDoor.Tag is
Revit's Mark, a label in the model, not the number on the door (read as evidence until 2026-11-29).
"""

from handlers.base import Need, operational


def map_led(ctx):
    """N/A when every class finds its destination by map; else None (the survey decides)."""
    if all(c.get("finds_destination", "map") == "map" for c in ctx.robots.values()):
        return "every class finds its destination from the building's graph; V5 applies to one that reads door signs"
    return None


NEEDS = (
    Need("zone.front_doors", "06c", "each flat's front door"),
    Need("door.unit_sign", "survey", "a legible unit number at each front door: its side, height above the floor, contrast"),
    Need("robot.finds_destination", "00", "how the class finds its door: map or signs"),
)


CHECK = operational("V5", NEEDS, not_applicable=map_led)
