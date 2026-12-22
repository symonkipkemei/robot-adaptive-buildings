"""The frameworks (00): what every step checks, its thresholds and its score, in one place.

    00-frameworks/robot/          O1: robot classes C1-C7, computed from the robot catalogue (robot_classes.py)
    00-frameworks/building/       O2: the features, each with its fit rule and role, built from O2 §2 (build_catalogue.py)
    00-frameworks/network/        O3: how robots move over time, the success thresholds, the disruptions N1–N5
    00-frameworks/certification/  O4: the gate, pillars, scores and levels

Each is edited in one place, and every step reads it here:
- a feature, its threshold or its role in O2 §2;
- a robot in the robot catalogue;
- a threshold in network.json;
- a level in certification.json.

Then rebuild from 00, and the change ripples through the pipeline.
"""

import json
from pathlib import Path

from pipeline_outputs import outputs

FRAMEWORKS = Path(__file__).resolve().parent / "00-frameworks"
ROBOT_CLASSES = outputs("00-frameworks/robot") / "robot-classes.json"
BUILDING_FEATURES = FRAMEWORKS / "building" / "building-features-catalogue.json"


def network():
    """The network and disruption framework: {simulation, success, disruptions}."""
    return json.loads((FRAMEWORKS / "network" / "network.json").read_text())


def certification():
    """The certification framework: {gate, pillars, scores, levels, report}."""
    return json.loads((FRAMEWORKS / "certification" / "certification.json").read_text())


def features():
    """{feature id: feature} from the building framework."""
    return {f["id"]: f for f in json.loads(BUILDING_FEATURES.read_text())["features"]}


def roles(role):
    """[feature id] with this role ("passage", "doorstep" or "flag"), from O2 §2 through the building framework."""
    return sorted(f for f, v in features().items() if v["role"] == role)
