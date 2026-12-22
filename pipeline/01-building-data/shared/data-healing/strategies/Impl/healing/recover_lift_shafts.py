"""Heals the IFC: gives a room to every stop of a lift whose shaft the export left as a void (utils/lift_shafts.py),
marked in Pset_SpaceRecovery as a lift, so a lift door joins its landing to its shaft instead of opening onto nothing.

Runs after recover-spaces, so the stair rooms it looks into are the final ones, and its names follow theirs.
"""

import ifcopenshell

from utils import lift_shafts, space_writer


def heal(source, target):
    """Writes target with the lift shafts' rooms; returns one line on the total, then one per stop."""
    f = ifcopenshell.open(str(source))
    shafts = lift_shafts.find(f)
    can_write = f.schema.startswith("IFC4")
    names = space_writer.next_names(f)
    lines = [f"recovered {len(shafts) if can_write else 0} lift shaft stop(s) left as a void"
             + ("" if can_write or not shafts else f" (none written: {f.schema} can't hold them)")]
    for gap in shafts:
        centre = gap.footprint.representative_point()
        label = f"{gap.footprint.area:.2f} m2 at ({centre.x:.1f}, {centre.y:.1f}) on {gap.storey.Name}, {gap.z0:.2f} to {gap.z1:.2f} m"
        if can_write:
            name = next(names)
            space_writer.add_space(f, gap, name, lift=True)
            lines.append(f"  R{name} recovered (lift shaft): {label}")
        else:
            lines.append(f"  left: {label}")
    f.write(str(target))
    return "\n".join(lines)
