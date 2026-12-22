"""05 step 1, zones: the zone nodes. The street, each common space, each flat (definition §2).

    site    bot:Site, the street; one node however many entrances           site
    space   each bot:Space in the CommonParts zone                           R30
    flat    each bot:Zone with zoneType Flat; all its rooms are one node      F1

Rooms inside flats are not nodes: the robot stops at the front door. A space in no zone is not a node either; an
element that touches one is reported by step 2.

    add(build)
"""

from _lib_.inputs import bare


def add(b):
    i, g = b.inputs, b.g
    g.add_node("site", layer="zone", type="site")
    common = {z for z, n in i.node.items() if n["type"] == "bot:Zone" and n.get("zoneType") == "CommonParts"}
    for s, z in sorted(i.zone_of.items()):
        if z in common:
            n = i.node[s]
            g.add_node(bare(s), layer="zone", type="space", ref=s, globalId=n.get("globalId"), name=n.get("name"),
                       storey=i.storey_of.get(s), x=n.get("x"), y=n.get("y"), z=n.get("z"))
    for z, n in sorted(i.node.items()):
        if n["type"] == "bot:Zone" and n.get("zoneType") == "Flat":
            g.add_node(bare(z), layer="zone", type="flat", ref=z, frontDoors=[])   # place: step 2, from its front doors


def zone_node(i, kg_id):
    """The zone node a knowledge-graph space (or the site) belongs to: the space itself if common, its flat if in one,
    None if in no zone. Shared by steps 2 and 3."""
    if kg_id == "site":
        return "site"
    z = i.zone_of.get(kg_id)
    if z is None:
        return None
    return bare(kg_id) if i.node[z].get("zoneType") == "CommonParts" else bare(z)
