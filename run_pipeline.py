"""Run the whole pipeline on one building: an IFC in, a readiness report per robot type out.

    python run_pipeline.py path/to/model.ifc                 # case named after the file
    python run_pipeline.py path/to/model.ifc --case "D-A"    # case named D-A
    python run_pipeline.py --synthetic                       # generate the synthetic building and run on it
    python run_pipeline.py --synthetic --check               # ... and compare with its expected answers
    python run_pipeline.py --case "D-A" --from 03            # rerun from the knowledge graph on a case already handed over

Steps, each its own process (no step imports another step's code):

    00  robot classes          pipeline/00-frameworks/robot/robot_classes.py
    01  IFC handover           the IFC copied to <outputs>/01-building-data/ifc/<case>/<case>.ifc
    02  building analysis      heal, export spaces, 02a elements, 02b rooms, 02c zones, 02d building checks
    03  knowledge graph        pipeline/03-knowledge-graph/knowledge_graph_service.py
    04  navigation graph       04a build, 04b label, 04c connect, 04d classify
    05  access graph           pipeline/05-access-graph/access_graph_service.py
    06  simulation             pipeline/06-simulation/deliveries.py (every robot type to every front door, N1-N5)
    07  report                 pipeline/07-certification/certification.py: certificate.json and report.md

Outputs go to `outputs/` at the repository root, or to the folder named by RAB_OUTPUTS.
A step that fails stops the run; its output is printed above the error.
"""

import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent
P = REPO / "pipeline"
sys.path.insert(0, str(P))
from pipeline_outputs import ROOT, outputs  # noqa: E402

SYNTHETIC = "SYN - Synthetic Building"
STEPS = ["00", "01", "02", "03", "04", "05", "06", "07"]


def run(label, script, *args):
    """Runs one step script in its own folder; stops the pipeline if it fails."""
    print(f"\n=== {label}: {script.relative_to(REPO)} {' '.join(map(str, args))}", flush=True)
    started = time.time()
    code = subprocess.run([sys.executable, str(script), *map(str, args)], cwd=script.parent,
                          env=os.environ | {"RAB_OUTPUTS": str(ROOT)}).returncode
    print(f"--- {label}: exit {code} in {time.time() - started:.1f} s", flush=True)
    if code != 0:
        sys.exit(f"{label} failed (exit {code}). Fix the cause and rerun with --from {label.split()[0]}.")


def hand_over(ifc, case):
    """Copies the IFC to where every step looks for a case."""
    target = outputs("01-building-data/ifc") / case / f"{case}.ifc"
    target.parent.mkdir(parents=True, exist_ok=True)
    if ifc.resolve() != target.resolve():
        shutil.copyfile(ifc, target)
    print(f"\n=== 01 IFC handover: {target}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ifc", nargs="?", type=Path, help="the building's IFC4 file")
    ap.add_argument("--case", help="the case name (default: the IFC's file name without .ifc)")
    ap.add_argument("--synthetic", action="store_true", help="generate the synthetic building and run on it")
    ap.add_argument("--check", action="store_true", help="with --synthetic: compare the results with expected.json")
    ap.add_argument("--from", dest="start", choices=STEPS, default="00", help="start at this step")
    args = ap.parse_args()

    if args.synthetic:
        case = SYNTHETIC
    elif args.case or args.ifc:
        case = args.case or args.ifc.stem
    else:
        ap.error("give an IFC, --case for a case already handed over, or --synthetic")
    todo = STEPS[STEPS.index(args.start):]
    print(f"case: {case}\noutputs: {ROOT}\nsteps: {' '.join(todo)}")

    if "00" in todo:
        run("00 robot classes", P / "00-frameworks/robot/robot_classes.py")
    if "01" in todo:
        if args.synthetic:
            run("01 synthetic building", P / "01-building-data/synthetic/synthetic_building.py")
        elif args.ifc:
            if not args.ifc.exists():
                sys.exit(f"No IFC at {args.ifc}.")
            hand_over(args.ifc, case)
        elif not (outputs("01-building-data/ifc") / case / f"{case}.ifc").exists():
            sys.exit(f"No IFC handed over for {case!r}: give the IFC path.")
    if "02" in todo:
        run("02 building analysis", P / "02-building-analysis/run_building_analysis.py", case, "--force")
    if "03" in todo:
        run("03 knowledge graph", P / "03-knowledge-graph/knowledge_graph_service.py", case)
    if "04" in todo:
        nav = P / "04-navigation-graph"
        run("04 navigation graph (04a build)", nav / "04a-build-graph/build_graph_service.py", case)
        run("04 navigation graph (04b label)", nav / "04b-label-graph/label_graph_service.py", case)
        run("04 navigation graph (04c connect)", nav / "04c-connect-graph/connect_graph_service.py", case)
        run("04 navigation graph (04d classify)", nav / "04d-classify-graph/classify_graph_service.py", case)
    if "05" in todo:
        run("05 access graph", P / "05-access-graph/access_graph_service.py", case)
    if "06" in todo:
        run("06 simulation", P / "06-simulation/deliveries.py", case)
    if "07" in todo:
        run("07 report", P / "07-certification/certification.py", case)
    if args.synthetic and args.check:
        run("check expected", P / "01-building-data/synthetic/check_expected.py")

    print(f"\nDone. Report: {outputs('07-certification') / case / 'report.md'}")


if __name__ == "__main__":
    main()
