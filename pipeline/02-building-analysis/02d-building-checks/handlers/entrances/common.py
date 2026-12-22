"""Helpers shared by two or more entrances handlers."""




def entrances(ctx):
    return [d for d in ctx.doors if d["cls"] == "entrance"]


def front_doors(ctx):
    ids = {d for z in ctx.zones["zones"] for d in z.get("front_doors", [])}
    return [d for d in ctx.doors if d["id"] in ids]
