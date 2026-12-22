"""03 step 2, spatial: the bot: places. The site, the building, its storeys, its spaces and the zones that hold them.

    bot:Site      the street outside; every route starts here            site
    bot:Building  the case                                               building
    bot:Storey    each storey 01's rooms stand on, at the median of
                  their floor heights                                    storey/Level 1
    bot:Space     each of 01's rooms, with 02b's shape as spaceType      space/R30
    bot:Zone      each of 02c's flats, and the common parts              zone/F1, zone/common

Edges: bot:hasBuilding (site -> building), bot:hasStorey, bot:hasSpace (storey -> space and zone -> space),
bot:containsZone. Leaves for 03 the storeys' levels, the rooms' footprints and each front door's flat.

    add(build)
"""

from _lib_ import ids
from _lib_.geometry import footprint, storey_levels

SPACE_TYPE = {"circulation": "Circulation", "room": "Room"}   # 02b's shape -> rr:spaceType


def add(b):
    g, spaces, zones = b.graph, b.inputs.spaces, b.inputs.zones
    g.node(ids.SITE, "bot:Site")
    g.node(ids.BUILDING, "bot:Building", name=b.inputs.case)
    g.edge(ids.SITE, ids.BUILDING, "bot:hasBuilding")

    b.storeys = storey_levels(spaces["rooms"])
    for s, z in sorted(b.storeys.items(), key=lambda kv: kv[1]):
        g.edge(ids.BUILDING, g.node(ids.storey(s), "bot:Storey", name=s, floorLevel=z), "bot:hasStorey")

    for r in spaces["rooms"]:
        b.footprints[r["id"]] = (r["storey"], footprint(r["footprint"]), r["z"])
        inside = b.footprints[r["id"]][1].representative_point()   # always inside, unlike the centroid of an L
        shape = b.inputs.shapes.get(r["id"], {})
        sid = g.node(ids.space(r["id"]), "bot:Space", globalId=r.get("global_id"), name=r["name"],
                     x=round(inside.x, 3), y=round(inside.y, 3), z=r["z"], spaceType=SPACE_TYPE.get(shape.get("shape")),
                     use="StairCore" if r.get("stair") else None,     # 01: a stair stands in it; no other use is read yet
                     area=r["area"], width=shape.get("width"))
        g.edge(ids.storey(r["storey"]), sid, "bot:hasSpace")

    for z in zones["zones"]:
        zid = g.node(ids.zone(z["id"]), "bot:Zone", zoneType="Flat", area=z["area"])
        g.edge(ids.BUILDING, zid, "bot:containsZone")
        for r in z["rooms"]:
            g.edge(zid, ids.space(r), "bot:hasSpace")
        for d in z["front_doors"]:
            b.front_of[d] = zid
    g.node(ids.COMMON, "bot:Zone", zoneType="CommonParts")
    g.edge(ids.BUILDING, ids.COMMON, "bot:containsZone")
    for r in zones["common"]:
        g.edge(ids.COMMON, ids.space(r), "bot:hasSpace")
