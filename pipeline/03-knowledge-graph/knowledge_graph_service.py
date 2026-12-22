"""Step 03: the knowledge graph. One graph per building of what its things are, what was measured on them, and which
robot types they stop, on the step 03 ontology (00_ontology/: BOT places, elt: elements, rr: robot readiness).

Six steps, each its own file, run in order (the numbered files are imported by name):

    00_ontology/      the schema every step builds to and 05 checks against (no code: ontology-structure.md, .jsonc)
    01_tbox.py        rr:RobotType, rr:Feature from 00, once for every building           -> tbox.json, tbox.ttl
    02_spatial.py     bot: the site, building, storeys, spaces, zones                   ─┐
    03_elements/      elt: one file per element kind (doors, openings, stairs, ramps, lifts) ├ one building's graph
    04_checks.py      rr:Check, one per verdict 02d gave, per side when directional       ─┘
    05_validate.py    the graph against the schema; a graph with an error is never written
    06_export.py      Turtle                                                              -> knowledge-graph.v5.json, .v5.ttl

    00 robot types, features ─┐
    01 spaces, doors          ├──>  knowledge-graph.v5.json  ──>  04d, 05, 06, 07, the viewer
    02a-02d                  ─┘

Shared code is in _lib_/: inputs (reading 00-02, once per case), geometry (storeys, rooms at a point, stair ends), ids
(node ids), graph (the graph being built; nodes hold data, edges only their type).

    python knowledge_graph_service.py                                        # every case 02d checked
    python knowledge_graph_service.py "Building A" # one case (start here)
"""

import json
import sys
from importlib import import_module
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))                                   # the steps, numbered, so imported by name; _lib_/

from _lib_.graph import Build  # noqa: E402
from _lib_.inputs import OUTPUTS, cases, load  # noqa: E402

tbox_step, spatial_step, elements_step, checks_step, validate_step, export_step = (
    import_module(m) for m in ("01_tbox", "02_spatial", "03_elements", "04_checks", "05_validate", "06_export"))


def build(case, tbox):
    """One building's v5 graph, as a dict. Raises RuntimeError on stale inputs or an edge to no node."""
    b = Build(inputs=load(case), tbox=tbox)
    for step in (spatial_step, elements_step, checks_step):
        step.add(b)
    b.graph.check_edges(case, known=(n["id"] for n in tbox["nodes"]))
    return b.graph.as_json(case, sources=dict(checksDate=b.inputs.checks["date"], tbox=validate_step.TBOX))


def write_v5(case, tbox):
    """Build, validate and write one case's v5 graph and its Turtle. Returns (graph, [warning]).

    Raises RuntimeError on a validation error, before anything is written: a v5 file on disk has passed."""
    graph = build(case, tbox)
    errors, warnings = validate_step.validate(graph, tbox)
    if errors:
        raise RuntimeError(f"{case}: v5 graph has {len(errors)} validation errors, first: {errors[0]}")
    out = OUTPUTS / case / validate_step.GRAPH
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(graph, indent=1))
    export_step.write(graph, out.with_suffix(".ttl"), case)   # after the JSON, so a .ttl never outlives its graph
    return graph, warnings


def main():
    todo = cases(sys.argv[1:])
    print(f"{len(todo)} case(s) to build")
    tbox = tbox_step.build()
    OUTPUTS.mkdir(parents=True, exist_ok=True)
    (OUTPUTS / validate_step.TBOX).write_text(json.dumps(tbox, indent=1))
    triples = export_step.write(tbox, (OUTPUTS / validate_step.TBOX).with_suffix(".ttl"))
    print(f"T-Box: {tbox['counts']['robotTypes']} robot types, {tbox['counts']['features']} features, {triples:,} triples")
    failed = []
    for i, case in enumerate(todo, 1):
        try:
            v5, warnings = write_v5(case, tbox)
        except RuntimeError as e:          # one bad case should not stop the others
            failed.append((case, str(e)))
        else:
            print(f"[{i}/{len(todo)}] {case} v5: {len(v5['nodes']):,} nodes, {len(v5['edges']):,} edges, "
                  f"{v5['counts']['nodes'].get('rr:Check', 0):,} checks; {len(warnings)} warnings, "
                  f"{len(v5['reported'])} reported")
    print(f"done {len(todo) - len(failed)}/{len(todo)}")
    for case, why in failed:
        print(f"  FAILED {case}: {why}")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
