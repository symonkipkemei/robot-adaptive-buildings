"""Step 03's inputs: where each earlier step's output is, and how to read it. The one place 03 reads 00, 01 and 02.

Shared by every step file, so no two of them can read an input differently. load(case) reads one case's inputs once; each step takes what it needs from it.
"""

import json
import sys
from dataclasses import dataclass
from pathlib import Path

STEP = Path(__file__).resolve().parents[1]                     # 03-knowledge-graph/
FEATURES_DIR = STEP.parent                                      # features/
sys.path.insert(0, str(FEATURES_DIR))                           # pipeline_outputs
from pipeline_outputs import outputs  # noqa: E402

ROBOT_CLASSES = outputs("00-frameworks/robot") / "robot-classes.json"
FEATURES = FEATURES_DIR / "00-frameworks" / "building" / "building-features-catalogue.json"
SPACES = outputs("01-building-data/shared/data-assets")
ELEMENTS = outputs("02-building-analysis/02a-element-classification")
ROOMS = outputs("02-building-analysis/02b-room-classification")
ZONES = outputs("02-building-analysis/02c-zone-classification")
CHECKS = outputs("02-building-analysis/02d-building-checks")
OUTPUTS = outputs("03-knowledge-graph")
SCHEMA = STEP / "00_ontology" / "ontology-schema.jsonc"

UNJUDGED = ("NO FIT RULE", "BLOCKED", "N/A")   # 02d statuses with no verdict to write


def read(path):
    """The parsed JSON at path; exits with the step to run when it's missing."""
    if not path.exists():
        step = path.relative_to(outputs("")).parts[0]
        sys.exit(f"{path} not found: run step {step} for this case first (see README.md).")
    return json.loads(path.read_text())


def cases(selected):
    """[case] to build: the ones named, else every case 02d checked (02d is the last input to be written)."""
    known = sorted(p.name for p in CHECKS.iterdir() if (p / "building-checks.json").exists())
    unknown = [c for c in selected if c not in known]
    if unknown:
        sys.exit(f"no 02d building checks for {unknown}; known cases: {known}")
    return selected or known


def read_elements(case):
    """02a's elements.json for case. Raises RuntimeError when it predates 02a reading stairs (13 cases on
    2026-12-06): treating the missing list as "no stairs" would cut every upper floor off without saying why."""
    elements = read(ELEMENTS / case / "elements.json")
    if "stairs" not in elements:
        raise RuntimeError(f"{case}: 02a's elements.json has no stairs list, it is from before 02a read stairs: "
                           f"rerun 02a's element_classification.py for this case")
    return elements


@dataclass
class CaseInputs:
    """One case's inputs, read once: 01's spaces and doors, 02a's elements, 02b's room shapes, 02c's zones, 02d's checks."""
    case: str
    spaces: dict          # 01 spaces.json: rooms, doors
    elements: dict        # 02a elements.json: doors, stairs
    shapes: dict          # 02b rooms.json, by room id
    zones: dict           # 02c zones.json: zones, common
    checks: dict          # 02d building-checks.json


def load(case):
    """CaseInputs for case. Raises RuntimeError when 02a's output is stale (read_elements)."""
    return CaseInputs(case=case,
                      spaces=read(SPACES / case / "spatial" / "spaces.json"),
                      elements=read_elements(case),
                      shapes={r["id"]: r for r in read(ROOMS / case / "rooms.json")["rooms"]},
                      zones=read(ZONES / case / "zones.json"),
                      checks=read(CHECKS / case / "building-checks.json"))
