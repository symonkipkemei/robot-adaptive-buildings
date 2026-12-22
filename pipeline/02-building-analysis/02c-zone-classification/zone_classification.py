"""Step 02c: which zone each room belongs to (a flat, a shop: any unit of connected rooms), from the model with no hand step.

Finds the common spaces, then runs the strategies in strategies/zone_strategy_registry.py, each on the
rooms the last ones left. Rooms no strategy could place stay in "unassigned" for a person or a later
strategy; they are never guessed into a zone.

Reads 01's spaces.json, 02a's elements.json, 02b's rooms.json and the IFC's space boundaries. Writes
outputs/<case>/zones.json: {"case", "common": [room], "zones": [{id, storeys, area, rooms, front_doors,
method}], "unassigned": [{rooms, area}]}.

    python zone_classification.py [model.ifc ...]     # default: every IFC 04 healed
"""

import json
import sys
from pathlib import Path

from strategies.Impl.room_connectivity import groups
from strategies.zone_strategy_registry import ZONE_STRATEGIES
from utils import building_evidence, common_spaces, room_joins
from utils.building_evidence import FEATURES
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))   # pipeline/: pipeline_outputs
from pipeline_outputs import outputs  # noqa: E402

HERE = Path(__file__).parent
DEFAULT_INPUTS = outputs("01-building-data/shared/data-healing")
OUTPUTS = outputs("02-building-analysis/02c-zone-classification")


def room_number(room):
    """Sorts rooms by number, and any id with no digits after them: a model's room numbers can be text, such as 101A."""
    digits = "".join(character for character in room if character.isdigit())
    return (int(digits) if digits else float("inf"), room)


def in_order(rooms):
    return sorted(rooms, key=room_number)


def area(evidence, rooms):
    return round(sum(evidence.rooms[room]["area"] for room in rooms), 1)


def classify(case, ifc_path):
    """The contents of zones.json for one case."""
    evidence = building_evidence.read(case, ifc_path)
    common = common_spaces.find(evidence)
    unassigned, found = set(evidence.rooms) - common, []
    for assign in ZONE_STRATEGIES:
        for zone in assign(evidence, common, in_order(unassigned)):
            found.append(zone)
            unassigned -= zone["rooms"]

    found.sort(key=lambda zone: (min(evidence.rooms[room]["z"] for room in zone["rooms"]), min(map(room_number, zone["rooms"]))))
    zones = [{"id": f"F{number}", "storeys": sorted({evidence.rooms[room]["storey"] for room in zone["rooms"]}),
              "area": area(evidence, zone["rooms"]), "rooms": in_order(zone["rooms"]),
              "front_doors": zone["front_doors"], "method": zone["method"]} for number, zone in enumerate(found, 1)]
    joins = room_joins.find(evidence, common)
    left = [{"rooms": in_order(group), "area": area(evidence, group)} for group in groups(in_order(unassigned), joins)]
    return {"case": case, "common": in_order(common), "zones": zones, "unassigned": left}


if __name__ == "__main__":
    paths = [Path(p) for p in sys.argv[1:]] or sorted(DEFAULT_INPUTS.glob("*.ifc"))
    if not paths:
        sys.exit(f"No IFC in {DEFAULT_INPUTS}: run 04 heal_data.py first, or name the IFC.")
    for path in paths:
        if not path.exists():
            sys.exit(f"No IFC at {path}.")
    for path in paths:
        case = path.stem
        result = classify(case, path)
        target = OUTPUTS / case / "zones.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        json.dump(result, open(target, "w"), indent=1)
        print(f"{case}: {len(result['zones'])} zones,{len(result['common'])} common rooms ({', '.join(result['common'])}), "
              f"{sum(len(g['rooms']) for g in result['unassigned'])} rooms unassigned")
        for zone in result["zones"]:
            print(f"  {zone['id']}  {'+'.join(zone['storeys']):8s} {zone['area']:6.1f} m2  {len(zone['rooms']):2d} rooms  "
                  f"front doors {', '.join(zone['front_doors'])}  ({zone['method']})")
        for group in result["unassigned"]:
            print(f"  unassigned  {group['area']:6.1f} m2  {', '.join(group['rooms'])}")
        print(f"  -> {target}")
