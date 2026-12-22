"""Helpers shared by two or more horizontal handlers."""

from utils import geometry as g


def passable(ctx):
    return [d for d in ctx.doors if d["passable"]]


def door_items(ctx, doors):
    """One item per door side that lands in a room: {id, storey, door, sign, room}."""
    out = []
    for d in doors:
        for sign, room in ctx.door_sides(d):
            if room:
                out.append(dict(id=f"{d['id']}/{room['id']}", storey=d["storey"], door=d, sign=sign, room=room))
    return out


def corridor_widths(ctx):
    return [dict(id=r["id"], storey=r["storey"], room=r, width=g.clear_width(ctx.free(r))) for r in ctx.corridors]
