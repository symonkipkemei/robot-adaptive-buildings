"""Step 05: the access graph, in node form (definition v4). One graph per building of how each robot type gets from the
street to each flat's front door and back: zones and the elements crossed between them are nodes, each zone-element
link two arcs (approach, judged from that side; leave).

Six steps, each its own file, run in order (the numbered files are imported by name):

    00_definition/    the definition and schema every step builds to (no code)
    01_zones.py       zone nodes: the site, each common space, each flat                    ─┐
    02_elements.py    element nodes (door, front, stair, ramp, lift, opening) and arcs        │
    03_use.py         per robot type: use on spaces, elements, approach arcs (03's checks,    ├ one building's graph
                      00's capabilities)                                                      │
    04_navigation.py  witnesses, space parts, metres from the navigation graph               │
    05_results.py     reach, return, round trip, one-way, single points of failure, depth,   ─┘
                      metres, fewest fixes
    06_validate.py    the graph against the schema's rules; a graph with an error is never written

    00 robot types, catalogue ─┐
    03 knowledge-graph.v5.json ├──>  05-access-graph/<case>/access-graph.v4.json
    04c graph, 04d network    ─┘

06, 07, the viewer and 01's synthetic checks read the written graph back through _lib_/read.py. Shared code is in _lib_/: inputs (reading 00, 03, 04 once per case), graph (the
graph being built and its JSON), read (the written graph read back, for the steps after 05).

    python access_graph_service.py                                          # every case with v5 + 04d
    python access_graph_service.py "Building A"  # one case (start here)
"""

import json
import sys
from collections import Counter
from importlib import import_module
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))                                   # the steps, numbered, so imported by name; _lib_/

from _lib_.graph import Build  # noqa: E402
from _lib_.inputs import GRAPH_FILE, OUTPUTS, cases, load  # noqa: E402

STEPS = [import_module(m) for m in ("01_zones", "02_elements", "03_use", "04_navigation", "05_results")]
validate_step = import_module("06_validate")


def build(case):
    """One building's access graph, as a dict. Raises RuntimeError on inconsistent inputs or a validation error."""
    b = Build(inputs=load(case))
    for step in STEPS:
        step.add(b)
    graph = b.as_json()
    errors, _ = validate_step.validate(graph)
    if errors:
        raise RuntimeError(f"{case}: {len(errors)} validation errors, first: {errors[0]}")
    return graph


def main():
    todo = cases(sys.argv[1:])
    print(f"{len(todo)} case(s) to build")
    failed = []
    for i, case in enumerate(todo, 1):
        try:
            graph = build(case)
        except RuntimeError as e:          # one bad case should not stop the others
            failed.append((case, str(e)))
            continue
        out = OUTPUTS / case / GRAPH_FILE
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(graph, indent=1))
        flats = graph["counts"]["nodes"].get("flat", 0)
        print(f"[{i}/{len(todo)}] {case}: {len(graph['nodes'])} nodes {graph['counts']['nodes']}, {graph['counts']['arcs']} arcs; "
              f"reported {dict(Counter(r['kind'] for r in graph['reported']))}")
        for t, r in graph["results"].items():
            print(f"      {t}: round trip {len(r['roundTrip'])}/{flats} (certain {len(r['roundTripCertain'])}), "
                  f"one-way {len(r['oneWay'])}, single points of failure {len(r['singlePointsOfFailure'])}")
    print(f"done {len(todo) - len(failed)}/{len(todo)}")
    for case, why in failed:
        print(f"  FAILED {case}: {why}")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
