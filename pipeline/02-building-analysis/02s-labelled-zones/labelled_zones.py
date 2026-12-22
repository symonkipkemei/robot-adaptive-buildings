"""Step 02s: the labelled branch of the building analysis. Circulation, flats and front doors from the data's own labels.

The building analysis has two branches, by what the data knows:

    raw IFC (Revit)     rooms and doors only      02b, 02c infer circulation and flats from shape and connectivity
    labelled data          each room's type and unit  02s reads them (Swiss Dwellings, written by 01-building-data/swiss)

run_building_analysis.py picks the branch per case: a labelled case runs 02s in place of 02b and 02c, and 02s writes
rooms.json and zones.json where they would (same form, so 02d, 03, 05 and 06 read them unchanged). With --compare it is
also the benchmark for the inferred branch: it runs 02b and 02c on the same building into rooms.inferred.json and
zones.inferred.json and measures how well they found the flats, the front doors and the common rooms.

    labels -> circulation    a common (PUBLIC) corridor, staircase, lobby or lift
              flats          the rooms of one residential or commercial unit
              common         every PUBLIC room
              front door     a door between a flat's room and a common room

Reads 01's healed IFC and 01's spaces.json. Writes rooms.json (02b's folder) and zones.json (02c's folder); with
--compare also rooms.inferred.json, zones.inferred.json and comparison.json.

    python labelled_zones.py "<healed.ifc>"             # as run_building_analysis.py runs it
    python labelled_zones.py --compare "<healed.ifc>"   # and benchmark 02b and 02c against it
"""

import json
import shutil
import sys
from collections import defaultdict
from pathlib import Path

import ifcopenshell
import ifcopenshell.util.element as ue

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))   # pipeline/: pipeline_outputs
from pipeline_outputs import outputs  # noqa: E402

LABEL_PSET = "Pset_SwissDwellings"
CIRCULATION = {"CORRIDOR", "STAIRCASE", "LOBBY", "ELEVATOR", "CORRIDORS_AND_HALLS"}
UNITS = {"RESIDENTIAL", "COMMERCIAL"}
SPACES = outputs("01-building-data/shared/data-assets")
ROOMS = outputs("02-building-analysis/02b-room-classification")
ZONES = outputs("02-building-analysis/02c-zone-classification")
MATCH = 0.8              # an inferred flat matches a labelled one if they share this share of each other's rooms


def labels(ifc):
    """{room id: {AreaType, UnitUsage, UnitId}} from the rooms' Pset_SwissDwellings (05 names a room R<Name>)."""
    out = {}
    for sp in ifc.by_type("IfcSpace"):
        ps = ue.get_pset(sp, LABEL_PSET)
        if ps:
            out[f"R{sp.Name}"] = ps
    return out


def labelled_rooms(case, spaces, lab):
    """02b's rooms.json, from the labels: each room circulation if a common corridor, staircase, lobby or lift. 02b's
    shape measures (compactness, width) aren't computed: nothing downstream needs them, only the shape (02d: corridors)."""
    rooms = []
    for r in spaces["rooms"]:
        L = lab.get(r["id"], {})
        circ = L.get("UnitUsage") == "PUBLIC" and L.get("AreaType") in CIRCULATION
        rooms.append(dict(id=r["id"], name=r["name"], storey=r["storey"], area=r["area"], compactness=None, width=None,
                          shape="circulation" if circ else "room",
                          why=f"label: {str(L.get('AreaType', '?')).lower()} ({str(L.get('UnitUsage', '?')).lower()})"))
    return dict(case=case, source="labels (Pset_SwissDwellings)", rooms=rooms, unclassified=[],
                shapes={s: sum(1 for r in rooms if r["shape"] == s) for s in ("room", "circulation")})


def labelled_zones(case, spaces, lab):
    """02c's zones.json from the labels: flats are units, common is every PUBLIC room, front doors join the two."""
    room_of = {r["id"]: r for r in spaces["rooms"]}
    common = sorted((rid for rid, L in lab.items() if L.get("UnitUsage") == "PUBLIC" and rid in room_of), key=_num)
    units = defaultdict(list)
    unassigned = []
    for rid, L in lab.items():
        if rid not in room_of or L.get("UnitUsage") == "PUBLIC":
            continue
        if L.get("UnitUsage") in UNITS and L.get("UnitId"):
            units[L["UnitId"]].append(rid)
        else:
            unassigned.append(rid)
    cset = set(common)
    zones = []
    for k, (unit, rooms) in enumerate(sorted(units.items(), key=lambda kv: min(_num(r) for r in kv[1])), 1):
        rs = set(rooms)
        fronts = sorted(d["id"] for d in spaces["doors"] if rs & set(d["rooms"]) and cset & set(d["rooms"]))
        zones.append(dict(id=f"F{k}", unit=unit, storeys=sorted({room_of[r]["storey"] for r in rooms}),
                          area=round(sum(room_of[r]["area"] for r in rooms), 1), rooms=sorted(rooms, key=_num),
                          front_doors=fronts, method="labels (Swiss Dwellings unit)"))
    return dict(case=case, source="labels (Pset_SwissDwellings)", common=common, zones=zones,
                unassigned=[dict(rooms=[r], area=room_of[r]["area"]) for r in sorted(unassigned, key=_num)])


def compare(inferred, truth, inferred_rooms, truth_rooms):
    """How well the inferred branch (02b, 02c) found what the labels say: flats, front doors, common and circulation rooms."""
    def pr(found, true):
        found, true = set(found), set(true)
        hit = len(found & true)
        return dict(found=len(found), true=len(true), right=hit, precision=round(hit / len(found), 3) if found else None,
                    recall=round(hit / len(true), 3) if true else None)
    matched = 0
    for t in truth["zones"]:
        ts = set(t["rooms"])
        if any(len(ts & set(z["rooms"])) >= MATCH * len(ts) and len(ts & set(z["rooms"])) >= MATCH * len(z["rooms"])
               for z in inferred["zones"]):
            matched += 1
    circ = lambda rooms: [r["id"] for r in rooms["rooms"] if r["shape"] == "circulation"]
    return dict(
        flats=dict(true=len(truth["zones"]), inferred=len(inferred["zones"]), matched=matched,
                   note=f"a labelled flat counts as found if one inferred flat shares {MATCH:.0%} of each other's rooms"),
        front_doors=pr([d for z in inferred["zones"] for d in z["front_doors"]], [d for z in truth["zones"] for d in z["front_doors"]]),
        common_rooms=pr(inferred["common"], truth["common"]),
        circulation_rooms=pr(circ(inferred_rooms), circ(truth_rooms)))


def _num(rid):
    return int(rid[1:]) if rid[1:].isdigit() else 0


def run_inferred(ifc_path, case):
    """Run 02b and 02c on the case (the benchmark), into rooms.inferred.json and zones.inferred.json."""
    import subprocess
    here = Path(__file__).resolve().parents[1]
    py = sys.executable
    for script, arg in ((here / "02b-room-classification" / "room_classification.py", case),
                        (here / "02c-zone-classification" / "zone_classification.py", str(ifc_path))):
        run = subprocess.run([py, str(script), arg], capture_output=True, text=True)
        if run.returncode != 0:
            raise RuntimeError(f"{script.name} failed on {case}: {(run.stdout + run.stderr).strip().splitlines()[-1:]}")
    shutil.move(ROOMS / case / "rooms.json", ROOMS / case / "rooms.inferred.json")
    shutil.move(ZONES / case / "zones.json", ZONES / case / "zones.inferred.json")


def main():
    args = sys.argv[1:]
    bench = "--compare" in args
    args = [a for a in args if a != "--compare"]
    if len(args) != 1:
        sys.exit(__doc__)
    ifc_path = Path(args[0])
    case = ifc_path.stem
    lab = labels(ifcopenshell.open(str(ifc_path)))
    if not lab:
        sys.exit(f"{case}: no {LABEL_PSET} on its rooms: it isn't a labelled case; run 02b and 02c (the inferred branch)")
    spaces = json.loads((SPACES / case / "spatial" / "spaces.json").read_text())
    if bench:
        run_inferred(ifc_path, case)                       # before ours: 02b and 02c write where we write
    truth_rooms = labelled_rooms(case, spaces, lab)
    truth_zones = labelled_zones(case, spaces, lab)
    rooms_p, zones_p = ROOMS / case / "rooms.json", ZONES / case / "zones.json"
    rooms_p.parent.mkdir(parents=True, exist_ok=True)
    zones_p.parent.mkdir(parents=True, exist_ok=True)
    rooms_p.write_text(json.dumps(truth_rooms, indent=1))
    zones_p.write_text(json.dumps(truth_zones, indent=1))
    print(f"{case}: labelled: {len(truth_zones['zones'])} flats, {len(truth_zones['common'])} common rooms, "
          f"{sum(len(z['front_doors']) for z in truth_zones['zones'])} front doors")
    if not bench:
        return
    inferred_rooms = json.loads((ROOMS / case / "rooms.inferred.json").read_text())
    inferred_zones = json.loads((ZONES / case / "zones.inferred.json").read_text())
    cmp = compare(inferred_zones, truth_zones, inferred_rooms, truth_rooms)
    (zones_p.parent / "comparison.json").write_text(json.dumps(dict(case=case, **cmp), indent=1))
    f, d, c = cmp["flats"], cmp["front_doors"], cmp["common_rooms"]
    print(f"  benchmark: inferred found {f['matched']}/{f['true']} flats (of {f['inferred']} it made), front doors precision "
          f"{d['precision']} recall {d['recall']}, common rooms precision {c['precision']} recall {c['recall']}")


if __name__ == "__main__":
    main()
