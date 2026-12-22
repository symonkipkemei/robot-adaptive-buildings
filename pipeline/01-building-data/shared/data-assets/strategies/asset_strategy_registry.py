"""Which Python assets exist, and which a list of names means. To add an asset, list its strategy here."""

import sys

from strategies.Impl import inventory_asset, spaces_asset

ASSETS = {
    "spaces": spaces_asset.export,
    "inventory": inventory_asset.export,
}
DEFAULT_ASSETS = "spaces,inventory"


def select(names):
    """The strategies a comma-separated list selects, in its order. An unknown name stops the run and lists the names there are."""
    selected = [name.strip() for name in names.split(",")]
    for name in selected:
        if name not in ASSETS:
            sys.exit(f'No asset "{name}". The assets are: {", ".join(ASSETS)}.')
    return [ASSETS[name] for name in selected]
