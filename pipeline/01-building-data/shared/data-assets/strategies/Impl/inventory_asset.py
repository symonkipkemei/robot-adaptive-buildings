"""spatial/inventory.json: what else the IFC holds (utils/inventory_reader.py)."""

import json

from utils.case_paths import healed_ifc
from utils.inventory_reader import inventory


def export(case_dir, options):
    target = case_dir / "spatial" / "inventory.json"
    if options.dry_run:
        print(f"{case_dir.name}: would write spatial/inventory.json")
        return
    data = inventory(healed_ifc(case_dir.name))
    target.parent.mkdir(parents=True, exist_ok=True)
    json.dump(data, open(target, "w"), indent=1)
    present = {c: n for c, n in data["elements"].items() if n}
    print(f"{case_dir.name}: {len(data['storeys'])} storeys, {present} -> {target}")
