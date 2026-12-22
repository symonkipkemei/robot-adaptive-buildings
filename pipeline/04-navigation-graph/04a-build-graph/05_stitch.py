"""04a step 5, stitch: each grid point near the medial axis linked to it.

A grid point within half its own spacing of the medial axis is linked to the nearest medial-axis node, the link's
clearance the smaller of its two ends. A robot leaves one space's grid for the medial axis here, passes the door node on
the medial axis (04b), and takes the next space's grid.

    stitch(nodes, links, axis_ids, first, spacing): appends links [a, b, length, "stitch", clearance]
"""

import math

import shapely
from shapely.geometry import Point


def stitch(nodes, links, axis_ids, first, spacing):
    """Step 5 on one level, stitches: each grid point within half its spacing of the medial axis linked to the nearest
    medial-axis node."""
    if len(nodes) == first or not axis_ids:
        return
    axis_tree = shapely.STRtree(shapely.points([nodes[i][:2] for i in axis_ids]))
    for k in range(len(nodes) - first):
        x, y = nodes[first + k][:2]
        n = axis_ids[int(axis_tree.nearest(Point(x, y)))]
        d = math.dist((x, y), nodes[n][:2])
        if d <= spacing[k] / 2:
            links.append([first + k, n, d, "stitch", min(nodes[n][3], nodes[first + k][3])])
