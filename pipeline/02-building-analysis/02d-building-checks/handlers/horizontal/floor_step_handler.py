"""P4 Steps on the route: at each entrance and within a floor.

A step stops every robot that can't climb it, at the door in from the street as much as between two rooms.
Recognised by: each entrance, the floor outside it at the robot's approach point (02a), and the step from it to the
door's foot; and a change in floor level inside one storey, on a route. Merged from E1 (step at each entrance) on
2026-11-29: one test, `fit <= max_step`, in two places (door thresholds stay P3).
"""

from handlers.base import Check, Need, Proposal, grade
from handlers.entrances.common import entrances
from handlers.horizontal.common import passable


def floor_steps(ctx):
    """A step within one storey: a door between two rooms on the same storey whose floors differ."""
    items = []
    for d in passable(ctx):
        rooms = [ctx.room[r] for r in d["rooms"] if r in ctx.room]
        if len(rooms) == 2 and rooms[0]["storey"] == rooms[1]["storey"]:
            items.append(dict(id=d["id"], storey=d["storey"], step=round(abs(rooms[0]["z"] - rooms[1]["z"]), 3), where="floor"))
    return items


def entrance_steps(ctx):
    """Each entrance: the step between the floor outside it, at the robot's approach point, and the door's foot (02a,
    up or down). None where no floor is modelled outside: untested, not assumed flush."""
    return [dict(id=d["id"], storey=d["storey"], step=d["info"].get("step"), drop=d["info"].get("street_drop"),
                 way=d["info"].get("way_down"), where="entrance") for d in entrances(ctx)]


def evaluate(rule, ctx):
    """Every step on the route against each class's highest step. An entrance whose floor sits above the street (the
    building's lowest outdoor floor at a door) is judged at the door, and the way down named: a stair or ramp if
    modelled (S1, M1 judge them), else untested."""
    ents = entrance_steps(ctx)
    res = grade(rule, ctx, ents + floor_steps(ctx), lambda i: abs(i["step"]) if i["step"] is not None else None, "step")
    bare = [i["id"] for i in ents if i["step"] is None]
    if bare:
        res.proposals += [Proposal("model the ground or paving outside the entrance (site, IfcSlab)", i, kind="data") for i in bare]
    for i in [i for i in ents if i["drop"] and i["drop"] > 0.02]:
        if i["way"]:
            res.untested.append(f"{i['id']}: its floor outside is {i['drop']:.2f} m above the street, down a {i['way']} "
                                f"({'S1' if i['way'] == 'stair' else 'M1'} judges it)")
        else:
            res.untested.append(f"{i['id']}: its floor outside is {i['drop']:.2f} m above the street, and no stair or "
                                "ramp down is modelled")
            res.proposals.append(Proposal(f"model the steps or ramp down from the floor outside ({i['drop']:.2f} m)", i["id"], kind="data"))
    return res


NEEDS = (
    Need("door.class", "06a", "entrance, fire escape, internal, cupboard", required=False),
    Need("entrance.step", "06a", "the step from the floor outside, at the approach point, to the door's foot", required=False),
    Need("door.passable", "05", "01's flag: not a fixed leaf or a hatch under 1.8 m"),
    Need("door.rooms", "05", "the rooms within 0.3 m of each door"),
    Need("room.floor_z", "05", "IfcSpace floor level"),
    Need("robot.max_step", "00", "the highest step it climbs", required=False),
)


CHECK = Check("P4", evaluate, needs=NEEDS)
