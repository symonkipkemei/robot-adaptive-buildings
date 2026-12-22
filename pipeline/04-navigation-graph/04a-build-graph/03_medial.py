"""04a step 3, medial: the medial axis of the scope, every point and link with its clearance.

The medial axis is the line through the middle of every space: the points equally far from two walls. It is built from
shapely's Voronoi diagram of the scope's boundary, densified every MEDIAL_STEP m, kept where it lies inside. Each point
stores its clearance (its distance to the nearest wall: half the free width there) and each link the least clearance
along it, sampled every SAMPLE m, both measured to the free floor's walls (step 1), never the scope's cut. It passes
through every doorway at its narrowest point, so a door is judged exactly, and it is the part of the graph always
connected: the street, the doors, stairs and lifts join it.

    medial_axis(area, walls, nodes, links) -> [axis node ids]; appends nodes [x, y, "axis", clearance] and links
    [a, b, length, "axis", clearance]
"""

import math

import numpy as np
import shapely
import shapely.errors
from shapely.geometry import LineString, Point

MEDIAL_STEP = 0.05       # m: boundary sampling for the Voronoi medial axis (as in the 2026-11-18 experiments)
VORONOI_SNAP = 0.002     # m: snapping tolerance used only if GEOS fails on the exact points
SAMPLE = 0.02            # m: a link's clearance is the least distance to the boundary along it, sampled this often


def clearance_of(boundary, a, b):
    """Least distance from the segment a-b to the boundary, sampled every SAMPLE m."""
    line = LineString([a, b])
    n = max(2, int(line.length / SAMPLE) + 1)
    pts = shapely.points([line.interpolate(t, normalized=True).coords[0] for t in np.linspace(0, 1, n)])
    return float(shapely.distance(pts, boundary).min())


def medial(poly):
    """The medial axis of one free-floor polygon: (points [[x, y]], links [[i, j, clearance]])."""
    coords = np.unique(np.round(shapely.get_coordinates(shapely.segmentize(poly.boundary, MEDIAL_STEP)), 4), axis=0)
    pts = shapely.MultiPoint(coords)
    index, points, links = {}, [], []

    def node(p):
        key = (round(p[0], 6), round(p[1], 6))
        if key not in index:
            index[key] = len(points)
            points.append([float(p[0]), float(p[1])])
        return index[key]
    inside = poly.buffer(1e-9)
    try:
        cells = shapely.voronoi_polygons(pts, only_edges=True)
    except shapely.errors.GEOSException:
        # GEOS can fail to place near-coincident points ("Could not locate vertex"); snapping them to
        # VORONOI_SNAP lets it finish, at a precision far below the robots' sizes.
        cells = shapely.voronoi_polygons(pts, tolerance=VORONOI_SNAP, only_edges=True)
    for ln in shapely.get_parts(cells):
        cs = shapely.get_coordinates(ln)
        for a, b in zip(cs[:-1], cs[1:]):
            if inside.contains(LineString([a, b])):
                i, j = node(a), node(b)
                if i != j:
                    links.append([i, j, clearance_of(poly.boundary, a, b)])
    return points, links


def medial_axis(area, walls, nodes, links):
    """Step 3 on one level: the medial axis of each piece of the scope, every point and link with its clearance.
    Appends to nodes [x, y, "axis", clearance] and links [a, b, length, "axis", clearance]; returns the axis node ids.
    """
    axis_ids = []
    for poly in [p for p in shapely.get_parts(area) if p.area >= 0.25]:
        points, ls = medial(poly)
        base = len(nodes)
        for x, y in points:
            axis_ids.append(len(nodes))
            nodes.append([x, y, "axis", float(shapely.distance(Point(x, y), walls))])
        for i, j, _ in ls:
            a, b = nodes[base + i][:2], nodes[base + j][:2]
            links.append([base + i, base + j, math.dist(a, b), "axis", clearance_of(walls, a, b)])
    return axis_ids
