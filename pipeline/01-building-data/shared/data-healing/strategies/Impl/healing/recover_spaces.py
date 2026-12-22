"""Heals the IFC: gives a room to every enclosed place a door reaches that the export left without one, and to every
stair core (since 2026-11-14: a door into a core had no room on the stair's side), marked as a stair.

Rooms can go missing by omission, or because Revit couldn't place them. Later steps only know a place through
its room, so a missing one leaves a hole in the results, and can cut a flat in two. This assesses every gap
(utils/space_gaps.py) and recovers the ones with a door, each marked with Pset_SpaceRecovery so results can
always tell a recovered room from a modelled one. It can't split an open-plan room: that needs room separation
lines in the model.
"""

import ifcopenshell

from utils import space_gaps, space_writer


def heal(source, target):
    """Writes target with the recovered rooms; returns one line on the total, then one per gap."""
    f = ifcopenshell.open(str(source))
    gaps = space_gaps.find(f)
    recoverable = [gap for gap in gaps if gap.status in ("recoverable", "stair")]
    can_write = f.schema.startswith("IFC4")
    names = space_writer.next_names(f)
    lines = [f"recovered {len(recoverable) if can_write else 0} of {len(gaps)} gaps with no room"
             + ("" if can_write or not recoverable else f" (none written: {f.schema} can't hold them)")]
    for gap in gaps:
        centre = gap.footprint.representative_point()
        label = f"{gap.footprint.area:.2f} m2 at ({centre.x:.1f}, {centre.y:.1f}) on {gap.storey.Name}"
        if gap.status in ("recoverable", "stair") and can_write:
            name = next(names)
            space_writer.add_space(f, gap, name, stair=gap.status == "stair")
            lines.append(f"  R{name} recovered{' (stair core)' if gap.status == 'stair' else ''}: {label}, {gap.z0:.2f} to {gap.z1:.2f} m")
        else:
            lines.append(f"  left, {gap.status}: {label}")
    f.write(str(target))
    return "\n".join(lines)
