"""01 data assets: runs the data assets, made from the healed IFC.

Each asset is a strategy in strategies/Impl/, listed in strategies/asset_strategy_registry.py:

    spaces      spatial/spaces.json       rooms and doors, which later steps read
    inventory   spatial/inventory.json    what else the IFC holds

    python export_assets.py [case ...] [--assets a,b] [--dry-run]

The default is every IFC the healing step wrote, and every asset.
"""

import argparse
import sys

from strategies.asset_strategy_registry import ASSETS, DEFAULT_ASSETS, select
from utils.case_paths import OUTPUTS, HEALED, healed_ifc

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("cases", nargs="*", help="default: every IFC 04 healed")
    parser.add_argument("--assets", default=DEFAULT_ASSETS, help=f"comma-separated, from: {', '.join(ASSETS)}")
    parser.add_argument("--dry-run", action="store_true", help="write nothing")
    args = parser.parse_args()

    strategies = select(args.assets)
    cases = args.cases or sorted(path.stem for path in HEALED.glob("*.ifc"))
    if not cases:
        sys.exit(f"No IFC in {HEALED}: run 04 heal_data.py first.")
    for case in cases:
        if not healed_ifc(case).exists():
            sys.exit(f"No healed IFC at {healed_ifc(case)}: run 04 heal_data.py on it first.")
    for case in cases:
        for export in strategies:
            export(OUTPUTS / case, args)
