"""spatial/spaces.json: the rooms and doors steps 05–12 and the viewer read (utils/spatial_extraction.py)."""

import time

from utils.case_paths import healed_ifc
from utils.spatial_extraction import extract, write


def export(case_dir, options):
    case = case_dir.name
    if options.dry_run:
        print(f"{case}: would write spatial/spaces.json")
        return
    t = time.time()
    spaces = extract(healed_ifc(case))
    written = write(spaces, case_dir / "spatial")
    rooms, doors = spaces["rooms"], spaces["doors"]
    storeys = sorted({r["storey"] for r in rooms if r["storey"]})
    joined = sum(len(d["rooms"]) == 2 for d in doors)
    print(f"{case}: {len(rooms)} rooms on {', '.join(storeys)}; {len(doors)} doors, "
          f"{joined} joining two rooms ({time.time() - t:.0f} s) -> {written}")
