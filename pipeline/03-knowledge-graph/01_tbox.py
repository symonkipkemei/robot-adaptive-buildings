"""03 step 1, T-Box: the robot types and building features every building's graph points at (ontology v5, §3).

One file for all buildings, so the 49 features and 7 robot types are never copied into each graph (the legacy graph
copies them). Built from 00's two files:

    00 robot-classes.json              ─┐
    00 building-features-catalogue.json ─┴─>  tbox.json  (rr:RobotType, rr:Feature)

Node ids: robotType/C1, feature/D2. A building graph's checks point at them with rr:robotType and rr:feature.
"""

from _lib_.ids import feature as feature_id, robot_type as robot_type_id
from _lib_.inputs import FEATURES, ROBOT_CLASSES, read

# Ontology v5's first pass (ontology-structure.md §3, "Directional"): features whose answer depends on the side the
# robot comes from. Held here until 00's catalogue publishes `directional` (ontology TODO, "00: add directional").
# L8 is left out: v5 splits it into the call button (directional) and the car buttons (not), and the catalogue
# still has one L8.
DIRECTIONAL = {"D2", "D4", "D5", "D6", "E2", "E3", "E4", "P2", "V5"}

# Catalogue `ifc_status` -> ontology `dataSource`.
DATA_SOURCE = {"measured": "ifcProperty", "derivable": "ifcGeometry", "pipeline": "pipeline", "not_in_ifc": "survey"}

# robot-classes.json key -> rr:RobotType attribute (the probe is a pipeline reference, not a robot: left out).
ROBOT_ATTRIBUTES = {
    "robots": "robotsOfType", "width": "width", "depth": "depth", "height": "height",
    "turning_diameter": "turningDiameter", "turn_radius": "turnRadius", "payload": "payload", "speed": "speed",
    "max_step": "maxStep", "max_riser": "maxRiser", "min_tread": "minTread", "max_slope": "maxSlope",
    "max_gap": "maxGap", "climbs_stairs": "climbsStairs", "door_access": "doorAccess", "lift_access": "liftAccess",
    "finds_destination": "findsDestination", "detects_glass": "detectsGlass", "push_force": "pushForce",
    "sources": "sources",
}


def camel(name):
    """maxStep for max_step."""
    head, *rest = name.split("_")
    return head + "".join(w.title() for w in rest)


def robot_type(c):
    """The rr:RobotType node for one of 00's classes. Values 00 doesn't have (None) are left out, never written."""
    label = c["label"].split(" ", 1)[1] if c["label"].startswith(c["id"].split(".")[-1].upper()) else c["label"]
    node = dict(id=robot_type_id(c["id"]), type="rr:RobotType", label=label)
    node.update({attr: c[key] for key, attr in ROBOT_ATTRIBUTES.items() if c.get(key) is not None})
    return node


def feature(f):
    """The rr:Feature node for one catalogue feature.

    elementAttribute and spaceAttribute are left out: the catalogue's `anchor` names an element kind (door), not an
    attribute, and the mapping is 00's to publish (ontology TODO, "Map the catalogue's names")."""
    fit = f.get("fit") or {}
    node = dict(id=feature_id(f["id"]), type="rr:Feature", parameter=f["parameter"], why=f.get("why"),
                origin=f.get("origin"), group=f.get("group"), subgroup=f.get("subgroup"),
                effect=f.get("role"), directional=f["id"] in DIRECTIONAL, checkKind=fit.get("kind"),
                op="in" if fit.get("kind") == "ability" else fit.get("op"),
                robotAttribute=camel(fit["from"]) if fit.get("from") else None,
                unit=f.get("unit"), threshold=f.get("threshold"), thresholdSources=f.get("threshold_sources"),
                dataSource=DATA_SOURCE.get(f.get("ifc_status")))
    return {k: v for k, v in node.items() if v is not None}


def build():
    """{ontologyVersion, sources, counts, nodes, edges} with every robot type and feature; no edges."""
    classes = read(ROBOT_CLASSES)
    catalogue = read(FEATURES)
    nodes = [robot_type(c) for c in classes["classes"] if c["id"] != "probe"]
    nodes += [feature(f) for f in catalogue["features"]]
    return dict(ontologyVersion="v5", sources=dict(robotClasses=ROBOT_CLASSES.name,
                                                    features=FEATURES.name,
                                                    featuresVersion=catalogue.get("framework_version")),
                counts=dict(robotTypes=sum(n["type"] == "rr:RobotType" for n in nodes),
                            features=sum(n["type"] == "rr:Feature" for n in nodes)),
                directed=True, multigraph=True, graph={}, nodes=nodes, edges=[])
