"""Run the building side of the pipeline (04 → 05 → 02a → 02b → 02c → 02d; a labelled case 02s in place of 02b, 02c) on each case, one at a time,
and keep what it produced in one place for later use.

Each step runs as its own process, exactly as by hand (no step imports another). A case stops at its
first failing step: that step's exit code and the end of its output are recorded, and the next case
starts. 01's IFC is the input, so a case is any folder 03 exported.

What is kept, per case, in __results__/building-analysis/<case>/:

    run.json              when, from which commit and IFC, each step's exit code, seconds and last lines
    04-check.txt          01's validation of the healed IFC
    05-spaces.json        01's rooms and doors
    05-inventory.json     01's inventory of the IFC
    06a-elements.json     door classes, entrances
    06b-rooms.json        room shapes
    06c-zones.json        flats and common rooms
    02d-building-checks.json   every O2 feature's status, findings, proposals and input coverage
    02d-building-checks-circulation.json   the same, judged on the circulation spaces only

and across cases, rebuilt after each case:

    index.json            per case: status, the step it stopped at, counts, and every feature's status
    feature-status.csv    one row per case, one column per feature: the status matrix
    input-coverage.csv    one row per case and input: how many elements have it (RQ2)

The healed IFC itself is not copied (it is large and git-ignored): 04 keeps it, and run.json names it.
A case whose run.json says it finished is skipped; --force reruns it. --from reruns from one step,
taking the earlier steps' records from the case's last run.json (their outputs are still on disk).

    python run_building_analysis.py                    # every case in 01's IFC handover
    python run_building_analysis.py "Building H"   # one case, by its folder name in the handover
    python run_building_analysis.py --force --dry-run  # say what would run
    python run_building_analysis.py --force --from 02d "<case>"   # only 02d again
"""

import argparse
import csv
import json
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # pipeline/: pipeline_outputs
from pipeline_outputs import ROOT, outputs  # noqa: E402

FEATURES = Path(__file__).resolve().parents[1]
REPO = FEATURES.parent
PYTHON = Path(sys.executable)
EXPORTS = outputs("01-building-data/ifc")
HEALED = outputs("01-building-data/shared/data-healing")
SPACES = outputs("01-building-data/shared/data-assets")
ANALYSIS = FEATURES / "02-building-analysis"
STORE = outputs("__results__") / "building-analysis"
TAIL = 15            # lines of a step's output kept in run.json
STEP_TIMEOUT = 3600  # s: a step still running after an hour is stopped and recorded as failed
# Exits that are a finding about the building, not a failure: the case goes on, with a warning.
GO_ON = {("06a", 2): "02a found no entrance: the building steps run on, but 05 and 06 can't start a robot"}


LABELS = b"Pset_SwissDwellings"   # rooms labelled by their data (01-building-data/swiss): the labelled branch


def labelled(case):
    """True if the case's IFC carries its rooms' labels, so 02s reads circulation, flats and front doors from them."""
    path = EXPORTS / case / f"{case}.ifc"
    if not path.exists():
        return False
    with open(path, "rb") as fh:
        return any(LABELS in chunk for chunk in iter(lambda: fh.read(1 << 20), b""))


def steps(case):
    """(step, script, arguments) in order, for one case. Two branches for the rooms (O2 §5): a raw IFC has 02b and 02c
    infer circulation and flats; a labelled one (Swiss Dwellings) has 02s read them, and 02b and 02c don't run."""
    healed = HEALED / f"{case}.ifc"
    rooms = [("06s", ANALYSIS / "02s-labelled-zones" / "labelled_zones.py", [healed])] if labelled(case) else [
        ("06b", ANALYSIS / "02b-room-classification" / "room_classification.py", [case]),
        ("06c", ANALYSIS / "02c-zone-classification" / "zone_classification.py", [healed])]
    return [
        ("04", FEATURES / "01-building-data/shared/data-healing" / "heal_data.py", [EXPORTS / case / f"{case}.ifc"]),
        ("05", FEATURES / "01-building-data/shared/data-assets" / "export_assets.py", [case]),
        ("06a", ANALYSIS / "02a-element-classification" / "element_classification.py", [healed]),
        *rooms,
        ("06d", ANALYSIS / "02d-building-checks" / "building_checks.py", [healed]),
    ]


def kept(case):
    """{name in the store: where the step wrote it}."""
    return {
        "04-check.txt": HEALED / f"{case}.check.txt",
        "05-spaces.json": SPACES / case / "spatial" / "spaces.json",
        "05-inventory.json": SPACES / case / "spatial" / "inventory.json",
        "06a-elements.json": outputs("02-building-analysis/02a-element-classification") / case / "elements.json",
        "06b-rooms.json": outputs("02-building-analysis/02b-room-classification") / case / "rooms.json",
        "06c-zones.json": outputs("02-building-analysis/02c-zone-classification") / case / "zones.json",
        "06s-comparison.json": outputs("02-building-analysis/02c-zone-classification") / case / "comparison.json",
        "02d-building-checks.json": outputs("02-building-analysis/02d-building-checks") / case / "building-checks.json",
        "02d-building-checks-circulation.json": outputs("02-building-analysis/02d-building-checks") / case / "building-checks-circulation.json",
    }


def commit():
    out = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--short", "HEAD"], capture_output=True, text=True)
    dirty = subprocess.run(["git", "-C", str(REPO), "status", "--porcelain", "--", str(FEATURES)], capture_output=True, text=True)
    return out.stdout.strip() + ("+uncommitted" if dirty.stdout.strip() else "")


def versions():
    out = subprocess.run([str(PYTHON), "-c", "import ifcopenshell, shapely, sys; "
                          "print(ifcopenshell.version, shapely.__version__, sys.version.split()[0])"], capture_output=True, text=True)
    ifc, shp, py = (out.stdout.split() + ["?"] * 3)[:3]
    return dict(ifcopenshell=ifc, shapely=shp, python=py)


def run_case(case, dry_run=False, start=None):
    """Runs the steps on one case; returns its run record. Stops at the first step that fails. With start,
    the steps before it are not run: their records come from the case's last run."""
    record = dict(case=case, started=datetime.now().isoformat(timespec="seconds"), commit=commit(), versions=versions(),
                  ifc=str((EXPORTS / case / f"{case}.ifc").relative_to(ROOT)), healed_ifc=str((HEALED / f"{case}.ifc").relative_to(ROOT)),
                  steps=[], status="finished", stopped_at=None)
    names = [s[0] for s in steps(case)]
    if start:
        before = json.load(open(STORE / case / "run.json"))
        record["steps"] = [s | dict(earlier_run=before["started"]) for s in before["steps"] if names.index(s["step"]) < names.index(start)]
        record["warnings"] = [w for w in before.get("warnings", []) if any(w == GO_ON.get((s["step"], s["exit"])) for s in record["steps"])]
    for step, script, args in steps(case)[names.index(start) if start else 0:]:
        command = [str(PYTHON), str(script), *map(str, args)]
        if dry_run:
            print(f"  would run {step}: {script.relative_to(FEATURES)} {' '.join(map(str, args))}")
            continue
        print(f"  {step} ...", end=" ", flush=True)
        started = time.time()
        try:
            out = subprocess.run(command, cwd=script.parent, capture_output=True, text=True, timeout=STEP_TIMEOUT)
            code, text = out.returncode, (out.stdout + out.stderr)
        except subprocess.TimeoutExpired as e:
            code, text = "timeout", f"stopped after {STEP_TIMEOUT} s\n{e.stdout or ''}"
        seconds = round(time.time() - started, 1)
        record["steps"].append(dict(step=step, exit=code, seconds=seconds, last_lines=text.strip().splitlines()[-TAIL:]))
        print(f"exit {code} in {seconds} s")
        if (step, code) in GO_ON:
            record.setdefault("warnings", []).append(GO_ON[step, code])
            continue
        if code != 0:
            record.update(status="stopped", stopped_at=step)
            break
    record["finished"] = datetime.now().isoformat(timespec="seconds")
    return record


def store(case, record):
    """Copies what the steps wrote into the store, with run.json; returns the files kept."""
    folder = STORE / case
    if folder.exists():
        shutil.rmtree(folder)                 # a rerun replaces the case whole, never mixes two runs
    folder.mkdir(parents=True)
    files = []
    for name, source in kept(case).items():
        if source.exists():
            shutil.copyfile(source, folder / name)
            files.append(name)
    record["kept"] = files
    json.dump(record, open(folder / "run.json", "w"), indent=1, ensure_ascii=False)
    return files


def build_index():
    """index.json, feature-status.csv and input-coverage.csv, from every case in the store."""
    cases, features, coverage = [], {}, []
    for folder in sorted(p for p in STORE.iterdir() if (p / "run.json").exists()):
        run = json.load(open(folder / "run.json"))
        entry = dict(case=run["case"], status=run["status"], stopped_at=run["stopped_at"], warnings=run.get("warnings", []),
                     commit=run["commit"],
                     finished=run.get("finished"), seconds=round(sum(s["seconds"] for s in run["steps"]), 1))
        if (folder / "05-spaces.json").exists():
            spaces = json.load(open(folder / "05-spaces.json"))
            entry |= dict(rooms=len(spaces["rooms"]), doors=len(spaces["doors"]),
                          storeys=len({r["storey"] for r in spaces["rooms"]}))
        if (folder / "06a-elements.json").exists():
            entry["door_classes"] = json.load(open(folder / "06a-elements.json"))["door_classes"]
        if (folder / "06c-zones.json").exists():
            entry["flats"] = len(json.load(open(folder / "06c-zones.json"))["zones"])
        if (folder / "02d-building-checks.json").exists():
            checks = json.load(open(folder / "02d-building-checks.json"))
            entry["statuses"] = checks["statuses"]
            features[run["case"]] = {c["id"]: c["status"] for c in checks["checks"]}
            for c in checks["checks"]:
                for n in c.get("needs", []):
                    coverage.append(dict(case=run["case"], feature=c["id"], input=n["input"], source=n["source"],
                                         required=n["required"], have=n["have"], of=n["of"]))
        cases.append(entry)
    json.dump(dict(built=datetime.now().isoformat(timespec="seconds"), cases=cases), open(STORE / "index.json", "w"),
              indent=1, ensure_ascii=False)
    ids = list(next(iter(features.values())).keys()) if features else []
    with open(STORE / "feature-status.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["case", *ids])
        for case, row in features.items():
            w.writerow([case, *(row.get(i, "") for i in ids)])
    with open(STORE / "input-coverage.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["case", "feature", "input", "source", "required", "have", "of"])
        w.writeheader()
        w.writerows(coverage)
    return cases


def finished(case):
    path = STORE / case / "run.json"
    return path.exists() and json.load(open(path))["status"] == "finished"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("cases", nargs="*", help="03 folder names; default: every case 03 exported")
    parser.add_argument("--force", action="store_true", help="rerun cases that already finished")
    parser.add_argument("--dry-run", action="store_true", help="say what would run; run and write nothing")
    parser.add_argument("--from", dest="start", choices=[s[0] for s in steps("")][1:],
                        help="rerun from this step; the earlier ones must have finished in the case's last run")
    args = parser.parse_args()

    cases = args.cases or sorted(p.name for p in EXPORTS.iterdir() if (p / f"{p.name}.ifc").exists())
    unknown = [c for c in cases if not (EXPORTS / c / f"{c}.ifc").exists()]
    if unknown:
        sys.exit(f"No 03 IFC for {unknown}: names are 01's folders in {EXPORTS}.")
    todo = [c for c in cases if args.force or not finished(c)]
    if args.start and (unrun := [c for c in todo if not finished(c)]):
        sys.exit(f"--from {args.start} needs a finished earlier run: {unrun} have none. Run them whole first.")
    print(f"{len(todo)} of {len(cases)} cases to run ({len(cases) - len(todo)} already finished; --force reruns them)")
    STORE.mkdir(parents=True, exist_ok=True)
    for n, case in enumerate(todo, 1):
        print(f"[{n}/{len(todo)}] {case}")
        record = run_case(case, args.dry_run, args.start)
        if args.dry_run:
            continue
        files = store(case, record)
        print(f"  {record['status']}{' at ' + record['stopped_at'] if record['stopped_at'] else ''}; kept {len(files)} files")
        build_index()
    if not args.dry_run:
        done = build_index()
        print(f"Store: {STORE} ({sum(c['status'] == 'finished' for c in done)} of {len(done)} cases finished)")
