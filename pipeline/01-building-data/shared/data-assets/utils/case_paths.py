"""Where a case's inputs and outputs are."""

from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[4]))   # pipeline/: pipeline_outputs
from pipeline_outputs import outputs  # noqa: E402

STEP = Path(__file__).parents[1]
HEALED = outputs("01-building-data/shared/data-healing")
GEOMETRY = outputs("01-building-data/ifc")
OUTPUTS = outputs("01-building-data/shared/data-assets")


def healed_ifc(case):
    return HEALED / f"{case}.ifc"


def images_dir(case):
    return GEOMETRY / case / "images"
