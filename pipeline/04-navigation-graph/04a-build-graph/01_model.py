"""04a step 1, model: the IFC read into what a robot moves on. The same for every robot.

TopologicPy's IFC.NavigationModel reads the IFC into walkable faces (slab tops, stair treads and landings, each with
its storey and kind), obstacles (walls, furniture, fittings, railings) and connectors (the stairs). Faces TopologicPy
rejects for micro-edges are rebuilt from their cleaned outlines (ifc-context §1.3).

From that, per level (a storey's floor faces at one height; a split level is its own): the **free floor**, the faces
minus the obstacles cut at body height, with the ends of the stairs that meet it joined on. Every clearance in the graph
is measured to its edges. The stair surfaces are kept for 04c's stairs, each with the point a robot stands on it
(inside its free part: the obstacles are only known here).

The model exists only in memory (about a minute on Building A), so build_graph_service.py builds it once per run.

    model(case) -> {levels: [{storey, z, polys}], stair_faces: [{f, z, poly, group, at}], solid, data, repaired}
"""

import math
import sys
from pathlib import Path

import numpy as np
import shapely
from shapely.geometry import LineString
from shapely.ops import unary_union

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parents[1]))                   # pipeline/: pipeline_outputs
from pipeline_outputs import outputs  # noqa: E402

MIN_EDGE = 1e-4          # m: boundary edges shorter than this are dropped when a face is rebuilt
SECTION_DIGITS = 6       # decimals (1 µm) a section point is rounded to, so the two triangles of one face meet
BODY = 0.1               # m: obstacles are cut this far above the floor, at three heights across a sloped face
LEVEL_Z = 0.02           # m: floor faces within this of each other in height on one storey are one level
MIN_AREA = 0.25          # m²: free-floor pieces smaller than this are slivers, skipped
TREAD_FREE = 0.3         # share of a stair face that must stay free for its stand point to be on the free part
STAIR_TOUCH = 0.06       # m: a stair face this close in plan to a level meets it
STAIR_RISE = 0.3         # m: ... and within one riser of it in height: one riser, never two (Building C's are
                         # 0.12-0.23 m; at 0.45 m links skipped a tread)


def _ring(wire, min_edge=MIN_EDGE):
    """A face boundary as ordered points, skipping edges shorter than min_edge."""
    from topologicpy.Edge import Edge
    from topologicpy.Topology import Topology
    from topologicpy.Vertex import Vertex
    segments = [[Vertex.Coordinates(Edge.StartVertex(e)), Vertex.Coordinates(Edge.EndVertex(e))]
                for e in Topology.Edges(wire)]
    segments = [s for s in segments if math.dist(*s) >= min_edge] or segments
    points = list(segments.pop(0))
    while segments:
        _, i, end = min((math.dist(points[-1], p), i, j) for i, s in enumerate(segments) for j, p in enumerate(s))
        points.append(segments.pop(i)[1 - end])
    return points[:-1] if math.dist(points[0], points[-1]) < 1e-3 else points


def _rebuild(face):
    """The same face, rebuilt from its cleaned boundary, keeping its storey, kind and source."""
    from topologicpy.Face import Face
    from topologicpy.Navigation import Navigation
    data = Navigation._Metadata(face)
    outer = _ring(Face.ExternalBoundary(face))
    z = sum(p[2] for p in outer) / len(outer)
    holes = [h for h in (_ring(w) for w in Face.InternalBoundaries(face)) if len(h) >= 3]   # micro-holes vanish
    fixed = Navigation._Face({"outer": outer, "holes": holes, "plane": [0, 0, z], "storey": data.get("storey"),
                              "kind": data.get("kind"), "source": data.get("source")})
    Navigation._Record(fixed)
    return fixed


def build_model(ifc_path):
    """IFC.NavigationModel, with the faces TopologicPy rejects rebuilt. Returns (model, faces repaired)."""
    from topologicpy.IFC import IFC
    from topologicpy.Navigation import Navigation
    model = IFC.NavigationModel(IFC.ModelByPath(str(ifc_path), silent=True))
    repaired = 0
    for faces in (model.faces, model.obstacles):
        for i, face in enumerate(faces):
            try:
                Navigation._Record(face)
            except ValueError:
                faces[i] = _rebuild(face)
                repaired += 1
    # Keep TopologicPy on exact solid sections: it checks the obstacle list by object identity.
    model._ifc["_obstacle_faces"] = tuple(id(f) for f in model.obstacles)
    assert Navigation._UseSolidObstacles(model)
    return model, repaired


def describe(model, repaired):
    """The model's storeys and counts, for navigation.json."""
    return dict(storeys=model.storeys, walkable_faces=len(model.faces), obstacles=len(model.obstacles),
                stair_pieces=sum(c["type"] == "stair" for c in model.connectors), faces_repaired=repaired)


def section(mesh, z):
    """A mesh's solid section at height z, as shapely geometry: TopologicPy's IFC._NavigationSection, made robust.

    TopologicPy joins the segments each triangle cuts at z only where their ends are exactly equal. The two
    triangles of one face cut it at points that differ in the last bit (0.9613649122807018 against ...019), so the
    outline doesn't close, polygonize finds nothing and the obstacle vanishes without a word. Measured 2026-11-28 at
    0.1 m above each obstacle's base: Building A lost 406 of 1,308 obstacles (164 of 556 walls) and half its obstacle
    area (242 m² of 499 m²); the synthetic building 30 of 405 walls, which let robots through partitions. Rounding
    each point to SECTION_DIGITS leaves 8 of 1,308 empty on Building A and none on the synthetic building.
    """
    from shapely.geometry import GeometryCollection, Polygon
    from shapely.ops import polygonize
    from topologicpy.Navigation import Navigation
    tol = Navigation._NavigationTolerance
    if not mesh or z < mesh["bounds"][0][2] - tol or z > mesh["bounds"][1][2] + tol:
        return GeometryCollection()
    if mesh.get("bounding_box"):
        lo, hi = mesh["bounds"]
        return shapely.geometry.box(lo[0], lo[1], hi[0], hi[1])
    v = np.asarray(mesh["vertices"])
    z += tol * 0.13                       # as TopologicPy: off the exact height of a horizontal face
    lines = []
    for tri in mesh["triangles"]:
        p = v[tri]
        hits = []
        for i, j in ((0, 1), (1, 2), (2, 0)):
            if p[i, 2] <= z < p[j, 2] or p[j, 2] <= z < p[i, 2]:
                q = p[i] + (z - p[i, 2]) / (p[j, 2] - p[i, 2]) * (p[j] - p[i])
                hits.append((round(float(q[0]), SECTION_DIGITS), round(float(q[1]), SECTION_DIGITS)))
        if len(hits) == 2 and hits[0] != hits[1]:
            lines.append(LineString(hits))
    if not lines:
        return GeometryCollection()
    parts = list(polygonize(unary_union(lines)))
    rings = [Polygon(p.exterior) for p in parts]
    return unary_union([p for p in parts if sum(r.covers(p.representative_point()) for r in rings) % 2 == 1])


def obstacle_cutter(model):
    """A function z -> the obstacles' solid section at height z, cached (as Navigation.Graph cuts them)."""
    cache = {}

    def solid(z):
        key = round(z, 3)
        if key not in cache:
            cuts = []
            for mesh in model._ifc["_obstacle_meshes"]:
                voids = unary_union([section(v, z) for v in model._ifc.get("_void_meshes", {}).get(mesh["source_id"], [])])
                cuts.append(section(mesh, z).difference(voids))
            cache[key] = unary_union(cuts)
        return cache[key]
    return solid


def free(shape, zs, solid):
    """The shape minus the obstacles cut at body height over each of its heights."""
    return shape.difference(unary_union([solid(z + BODY) for z in zs])).buffer(0)


def levels(data, solid, stair_faces=()):
    """[{storey, z, polys}]: each storey's floor faces grouped by height, as free floor.

    A stair face that meets a level (within STAIR_TOUCH in plan and one riser in height) is merged into
    it: the edge a robot steps off a stair onto is an opening, not a wall. Without this the medial axis
    reads the stairwell's edge as a wall, and the floor just off the top step records 0.11 m of clearance
    (Building C's internal stairs, which closed the whole upper floor to every class).
    """
    from topologicpy.Navigation import Navigation
    groups = []
    for f in data["faces"]:
        if f.get("kind") not in (None, "floor", "landing"):
            continue
        zs = [p[2] for p in f["outer"]]
        z = sum(zs) / len(zs)
        g = next((g for g in groups if g["storey"] == f["storey"] and abs(g["z"] - z) <= LEVEL_Z), None)
        if g is None:
            g = dict(storey=f["storey"], z=z, shapes=[])
            groups.append(g)
        g["shapes"].append(free(Navigation._Shape(f), (min(zs), z, max(zs)), solid))
    for g in groups:
        floor = unary_union(g["shapes"])
        ends = [s["poly"] for s in stair_faces
                if abs(s["z"] - g["z"]) <= STAIR_RISE and s["poly"].distance(floor) <= STAIR_TOUCH]
        if ends:
            g["shapes"].append(free(unary_union(ends).buffer(STAIR_TOUCH), (g["z"],), solid))
        g["stair_ends"] = len(ends)
        g["polys"] = [p for p in shapely.get_parts(unary_union(g.pop("shapes")).buffer(0)) if p.area >= MIN_AREA]
    return [g for g in groups if g["polys"]]


def stair_faces(data):
    """The stair's treads and landings: [{f, z, poly, group}], each with its height and the flight it belongs to."""
    from topologicpy.Navigation import Navigation
    return [dict(f=f, z=(f["plane"][2] if f.get("plane") else sum(p[2] for p in f["outer"]) / len(f["outer"])),
                 poly=Navigation._Shape(f), group=str(f.get("group", ""))) for f in data["connectors"] if f.get("type") == "stair"]


def stand_point(face, solid):
    """[x, y] where a robot stands on a stair face: a point inside its free part, or inside the whole face if obstacles
    take more than TREAD_FREE of it (a railing mustn't erase a tread)."""
    cleared = free(face["poly"], (face["z"],), solid)
    poly = cleared if cleared.area > TREAD_FREE * face["poly"].area else face["poly"]
    c = poly.representative_point()
    return [c.x, c.y]


def model(case):
    """Step 1 for `case`: its healed IFC (01) read into each level's free floor and the stair surfaces."""
    from topologicpy.Navigation import Navigation
    built, repaired = build_model(outputs("01-building-data/shared/data-healing") / f"{case}.ifc")
    data = Navigation._Data(built)
    solid = obstacle_cutter(built)
    faces = stair_faces(data)
    for f in faces:
        f["at"] = stand_point(f, solid)
    return dict(levels=levels(data, solid, faces), stair_faces=faces, solid=solid, data=data, repaired=repaired)
