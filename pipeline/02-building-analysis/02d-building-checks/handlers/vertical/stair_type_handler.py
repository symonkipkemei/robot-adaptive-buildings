"""S3 Stair turns: room to turn round a stair's inner corner on its landing (m).

A robot turns on the landing; too small a landing stops it. Recognised by: every turn on a landing, from 02a's stair
classes: its turning room, round the stair's inner corner.
"""

from handlers.base import PASS, Check, Need, Result, grade
from handlers.vertical.common import no_stairs


def evaluate(rule, ctx):
    """Every turn a stair makes on a landing, of any angle (02a: a U for a half-turn, an L for a quarter-turn): its
    turning room, the radius of the largest arc round the inner corner, through the turn, that fits on one level of
    the landing; against each climbing class's turn radius, its far corners' distance from the corner as it turns (00).
    A stair that never turns has nothing to judge here."""
    stairs = (ctx.elements or {}).get("stairs", [])
    turns = [(st, t) for st in stairs for t in st["turns"] if t["kind"] not in ("none", "unknown")]
    items = [dict(id=t["landing"]["element"], storey=ctx._storey_of(min(t["landing"]["levels"])), room=t["turning_room"],
                  stair=st["id"], turn=t["kind"], stepped=t["landing"]["step"])
             for st, t in turns if t["landing"] and t.get("turning_room") is not None]
    unseated = [f"{st['id']} turns {t['angle']}° with no landing found" for st, t in turns if not t["landing"]]
    unseated += [f"{st['id']} turns {t['angle']}° on {t['landing']['element']}: the turn couldn't be placed on it"
                 for st, t in turns if t["landing"] and t.get("turning_room") is None]
    if not items:
        return Result(PASS, f"no stair turns on a landing ({len(stairs)} stairs: {', '.join(sorted({st['type'] for st in stairs}))})",
                      untested=unseated, counts=dict(population=0))
    res = grade(rule, ctx, items, lambda i: i["room"], "turning room")
    res.untested += unseated
    res.untested += [f"{i['id']}: a stepped landing ({i['stepped']:.2f} m step); its turning room is on one level, so a "
                     "robot crosses the step mid-turn" for i in items if i["stepped"]]
    return res


NEEDS = (
    Need("stair.class", "06a", "each stair's runs, turns and landings, and each turn's room, from its geometry"),
    Need("robot.turn_radius", "00", "the footprint turned round a stair's inner corner, a margin each side"),
)


CHECK = Check("S3", evaluate, needs=NEEDS, not_applicable=no_stairs)
