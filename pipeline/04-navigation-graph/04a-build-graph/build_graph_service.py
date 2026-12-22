"""04a build graph: runs the five steps in order, then writes the levels' graph and its report.

    01_model.py    step 1  the IFC read into each level's free floor (walkable faces minus obstacles) and the stairs
    02_scope.py    step 2  per level, the free floor cut to the common rooms and a box across each door off them
    03_medial.py   step 3  the medial axis of the scope, every point and link with its clearance
    04_grid.py     step 4  each room's own grid, every point with its clearance; links within one room; none in doorways
    05_stitch.py   step 5  grid points linked to the nearest medial-axis point
    report.py              what the graph offers the classes of 00: doors reached, room for two; never in the graph

No robot sizes reach the graph: 04d decides per class. The levels are not joined here: steps, stairs, door nodes, the
street and lifts are 04c's (connect), after 04b gives each node its room.

Writes 04a-build/<case>/graphs/building.json: nodes [x, y, z, storey, kind, group] (kind "floor" for the medial axis,
"grid"), links [a, b, length, kind, clearance, rise] (kind "floor", "grid", "stitch"), and for 04c: "levels" (per
level: z, storey, its medial-axis node ids, its scope pieces as GeoJSON) and "stair_faces" (per tread and landing: z,
storey, kind, flight, outline as GeoJSON, the point a robot stands on). The report goes beside it, to
04a-build/<case>/report/: hybrid-<case>.json and a plan per level.

    python build_graph_service.py "<case>"
    python build_graph_service.py "<case>" --k=16                 # rows across each space (default 8): writes building-k16.json
"""

import json
import sys
import time
from importlib import import_module
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))                               # the steps, numbered, so imported by name
sys.path.insert(0, str(HERE.parent))                        # 04-navigation-graph/: graph_file, the file format
sys.path.insert(0, str(HERE.parents[1]))                   # pipeline/: pipeline_outputs
from graph_file import Graph, k_arg, k_file  # noqa: E402
from pipeline_outputs import outputs  # noqa: E402

model_step, scope_step, medial_step, grid_step, stitch_step = (
    import_module(m) for m in ("01_model", "02_scope", "03_medial", "04_grid", "05_stitch"))
import report  # noqa: E402
import shapely  # noqa: E402
from shapely.geometry import mapping  # noqa: E402

K_ROWS = grid_step.K_ROWS
OUTPUTS = outputs("04-navigation-graph/04a-build")
REPORT = "report"                                           # under OUTPUTS/<case>: hybrid-<case>.json and a plan per level


def build_level(L, rooms_here, doors_here, k_rows=K_ROWS):
    """Steps 2-5 on one level. Returns {nodes [x, y, kind, clearance], links [a, b, length, kind, clearance], floor,
    scope, sizes}, plus the report's parts (wide, shut, in_door)."""
    floor, area, walls = scope_step.scope(L, rooms_here, doors_here)                          # 2 scope
    nodes, links = [], []
    axis_ids = medial_step.medial_axis(area, walls, nodes, links)                             # 3 medial
    first, spacing, sizes = grid_step.grid(area, walls, rooms_here, nodes, links, axis_ids, k_rows)               # 4 grid
    stitch_step.stitch(nodes, links, axis_ids, first, spacing)                                # 5 stitch
    lv = dict(nodes=nodes, links=links, floor=floor, scope=area, sizes=sizes)
    lv.update(report.level_parts(lv, doors_here))
    return lv


def write_building(case, lvs, built, stair_faces, k=None):
    """Every level's graph in one file, not yet joined, with what 04c needs to join it. Returns a summary.

    Nodes [x, y, z, storey, kind, group]: kind "floor" for the medial axis, "grid" for grid points; links [a, b, length,
    kind, clearance, rise]: "floor" (the medial axis), "grid", "stitch". "levels" keeps every level, in order, with its
    medial-axis node ids (04c joins steps and stairs to those only, never to the grid: the medial axis is the part
    always connected and through every narrowest point) and its scope pieces of at least 0.25 m². Writes
    04a-build/<case>/graphs/building.json (building-k<k>.json for a run at --k).
    """
    g = Graph()
    levels = [dict(z=L["z"], storey=L["storey"], axis=[], scope=[]) for L in lvs]
    for _, lv, _, _ in built:
        L, here = lvs[lv["k"]], levels[lv["k"]]
        here["scope"] = [mapping(p) for p in shapely.get_parts(lv["scope"]) if p.area >= 0.25]
        ids = [g.node(x, y, L["z"], L["storey"], "floor" if kind == "axis" else "grid") for x, y, kind, _ in lv["nodes"]]
        here["axis"] = [ids[i] for i, n in enumerate(lv["nodes"]) if n[2] == "axis"]
        for a, b, _, kind, c in lv["links"]:
            g.edge(ids[a], ids[b], "floor" if kind == "axis" else kind, c)
    faces = [dict(z=f["z"], storey=f["f"]["storey"], kind=f["f"].get("kind") or "tread", group=f["group"],
                  outline=mapping(f["poly"]), at=f["at"]) for f in stair_faces]
    case_dir = OUTPUTS / case / "graphs"
    case_dir.mkdir(parents=True, exist_ok=True)
    json.dump(dict(graph_kind="hybrid", margin=None, node_fields=["x", "y", "z", "storey", "kind", "group"],
                   edge_fields=["a", "b", "length", "kind", "clearance", "rise"], nodes=g.nodes, edges=g.edges,
                   levels=levels, stair_faces=faces),
              open(case_dir / k_file("building.json", k), "w"))
    return dict(nodes=len(g.nodes), edges=len(g.edges), stair_faces=len(faces),
                stair_groups=len({f["group"] for f in faces}), path=str(case_dir / k_file("building.json", k)))


def run(case, draw_figures=True, k=None):
    """Build `case`'s graph (steps 1-5 on every level) at k rows across a space (None: K_ROWS, the default file),
    write it and the report; returns (report, per-level parts)."""
    k_rows = K_ROWS if k is None else k
    t = time.time()
    m = model_step.model(case)                                                                # 1 model
    lvs, stair_faces = m["levels"], m["stair_faces"]
    model_s = time.time() - t
    common, doors, _ = scope_step.common_rooms(case)
    tag = "" if k is None else f"-k{k}"                        # a run at --k is saved apart, never over the default
    out = dict(case=case, k_rows=k_rows, single_file=round(report.SINGLE_FILE, 3), fits=round(report.FITS, 3), levels=[],
               model_s=round(model_s, 1))
    built = []
    report_dir = OUTPUTS / case / REPORT
    report_dir.mkdir(parents=True, exist_ok=True)
    for i, (L, (here, doors_here)) in enumerate(zip(lvs, scope_step.per_level(common, doors, lvs))):
        if not here:
            continue
        t = time.time()
        lv = build_level(L, here, doors_here, k_rows)
        lv["k"] = i                                            # the level's index (not the k rows: that is k_rows)
        row, test = report.level_row(lv, L, here, doors_here, time.time() - t)
        row["figure"] = f"hybrid-{case}{tag}-{row['storey']} z{row['z']:g}.png"
        out["levels"].append(row)
        built.append((row, lv, doors_here, test))
        if draw_figures:
            report.draw(lv, doors_here, test, f"{case} · {row['storey']} (z {row['z']}): hybrid graph on the scope",
                        report_dir / row["figure"])
    tot = lambda key: sum(r[key] for r in out["levels"])
    out["total"] = dict(nodes=tot("nodes"), grid_nodes=tot("grid_nodes"), scope_m2=round(tot("scope_m2"), 1),
                        floor_m2=round(tot("floor_m2"), 1), wide_m2=round(tot("wide_m2"), 1), doors=tot("doors"),
                        doors_reached=tot("doors_reached"))
    out["total"]["per_class"] = {c: {key: sum(r["per_class"][c][key] for r in out["levels"]) for key in ("grid_points", "doors_reached")}
                                 for c in report.WIDTHS}
    out["building"] = write_building(case, lvs, built, stair_faces, k)
    json.dump(out, open(report_dir / f"hybrid-{case}{tag}.json", "w"), indent=1)
    return out, built


if __name__ == "__main__":
    k, args = k_arg(sys.argv[1:])
    if not args:
        sys.exit("Name the case: build_graph_service.py \"<case>\" (a folder in the IFC handover).")
    case = args[0]
    summary, _ = run(case, k=k)
    for r in summary["levels"]:
        p = r["route"] or {}
        sf = p.get("single_file", [])
        print(f"{r['storey']:9s} z {r['z']:6.2f}: scope {r['scope_m2']:6.1f} of {r['floor_m2']:6.1f} m², wide {r['wide_m2']:5.1f} m²; "
              f"{r['nodes']:5d} nodes ({r['grid_nodes']} grid); "
              f"doors {r['doors_reached']}/{r['doors']} reached, {r['doors_on_main_piece']} on the main piece; "
              f"route {p.get('route_m')} m, room for two {p.get('room_for_two')} (axis only {r['room_for_two_axis_only']}), "
              f"{len(sf)} single-file stretches ({sum(s['doorway'] for s in sf)} at doors), longest {max([s['m'] for s in sf], default=0)} m")
    print({k: v for k, v in summary["total"].items() if k != "per_class"})
    print("per class (grid points usable, doors reached):", {c: (v["grid_points"], v["doors_reached"]) for c, v in sorted(summary["total"]["per_class"].items())})
    print(f"-> {OUTPUTS / case}")
