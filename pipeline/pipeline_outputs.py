"""Where every step's outputs live: one store, shared by all steps.

    outputs("02-building-analysis/02d-building-checks")   ->  <store>/02-building-analysis/02d-building-checks

The store is `outputs/` at the repository root, or the folder named by the RAB_OUTPUTS environment variable.
A step's folder in the store mirrors its path under pipeline/. Each step reads its own outputs and other steps'
through this function only, so moving the store means changing one variable.

The IFC handover is `<store>/01-building-data/ifc/<case>/<case>.ifc`: put a model there (or let run_pipeline.py
copy it there) and every later step finds it by its case name.
"""

import os
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
ROOT = Path(os.environ.get("RAB_OUTPUTS") or REPO / "outputs").resolve()


def outputs(step):
    """The outputs folder of a step, by its path under pipeline/ ("01-building-data/shared/data-healing", ...)."""
    ROOT.mkdir(parents=True, exist_ok=True)
    return ROOT / step
