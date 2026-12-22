"""Step 4: heals and validates the IFC from 03, the file every later step reads.

Runs each healing in strategies/healing_registry.py on the IFC in turn, then each validation on the
result. Writes <outputs>/01-building-data/shared/data-healing/<name>.ifc and <name>.check.txt, whose first lines say what healing
changed, so an export that should have needed nothing stays visible. Exits 1 on any FAIL,
so a script chaining the steps stops here.

    python heal_data.py [model.ifc ...]     # default: every IFC 03 exported
"""

import shutil
import sys
import tempfile
from collections import Counter
from pathlib import Path

from strategies.healing_registry import HEALINGS, VALIDATIONS
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))   # pipeline/: pipeline_outputs
from pipeline_outputs import outputs  # noqa: E402

HERE = Path(__file__).parent
EXPORTS = outputs("01-building-data/ifc")
OUTPUTS = outputs("01-building-data/shared/data-healing")


def heal(source, target):
    """Runs the healings in turn, each on the last one's result; returns what each changed."""
    notes, current = [], source
    with tempfile.TemporaryDirectory() as work:
        for number, (name, run) in enumerate(HEALINGS.items()):
            result = Path(work) / f"{number}.ifc"
            notes.append(run(current, result))
            current = result
        shutil.copyfile(current, target)
    return notes


def validate(path):
    """Every validation's rows, as (level, requirement, message)."""
    return [row for run in VALIDATIONS.values() for row in run(path)]


if __name__ == "__main__":
    paths = [Path(p) for p in sys.argv[1:]] or sorted(EXPORTS.glob("*/*.ifc"))
    if not paths:
        sys.exit(f"No IFC in {EXPORTS}: run 03 export-geometry-assets.sh first, or name the IFC.")
    for path in paths:
        if not path.exists():
            sys.exit(f"No IFC at {path}.")

    OUTPUTS.mkdir(parents=True, exist_ok=True)
    failed = []
    for path in paths:
        target = OUTPUTS / f"{path.stem}.ifc"
        notes = heal(path, target)
        rows = validate(target)
        report = "\n".join(notes + ["", target.name] + [f"  {level:5s} {req:28s} {msg}" for level, req, msg in rows]) + "\n"
        target.with_suffix(".check.txt").write_text(report)
        print(report, end="")
        counts = Counter(level for level, _, _ in rows)
        print(f"  => {path.stem}: " + " ".join(f"{n} {level}" for level, n in sorted(counts.items())))
        if counts["FAIL"]:
            failed.append(path.stem)

    if failed:
        print(f"FAIL in: {', '.join(failed)}. Fix the model in Revit and export again (01).", file=sys.stderr)
        sys.exit(1)
    print(f"healed -> {OUTPUTS}")
