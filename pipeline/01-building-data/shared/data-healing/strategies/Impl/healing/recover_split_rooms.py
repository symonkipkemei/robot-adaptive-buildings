"""Heals the IFC: replaces a room the export drew over several rooms with one room per piece its partitions divide it
into (utils/room_splits.py). Each piece is marked in Pset_SpaceRecovery with SplitFrom, the original's name, and the
original is removed: kept, it would lie under the pieces, and every door would join three rooms (Building F).

Runs last, so the rooms it reads are the final ones and its names follow the other healings'.
"""

import ifcopenshell
import ifcopenshell.api.root

from utils import room_splits, space_writer
from utils.space_gaps import Gap


def heal(source, target):
    """Writes target with the split rooms; returns one line on the total, then one per room split."""
    f = ifcopenshell.open(str(source))
    splits = room_splits.find(f)
    can_write = f.schema.startswith("IFC4")
    names = space_writer.next_names(f)
    lines = [f"split {len(splits) if can_write else 0} room(s) their partitions divide"
             + ("" if can_write or not splits else f" (none written: {f.schema} can't hold them)")]
    for split in splits:
        areas = ", ".join(f"{p.area:.1f}" for p in sorted(split.pieces, key=lambda p: -p.area))
        label = (f"R{split.space.Name} on {split.storey.Name}, {sum(p.area for p in split.pieces) + split.left:.1f} m2 -> "
                 f"{len(split.pieces)} rooms ({areas} m2)" + (f", {split.left:.1f} m2 no door reaches left out" if split.left else ""))
        if not can_write:
            lines.append(f"  left: {label}")
            continue
        made = [f"R{name}" for name in (next(names) for _ in split.pieces)]
        for piece, name in zip(split.pieces, made):
            space_writer.add_space(f, Gap(split.storey, split.z0, split.z1, piece, "split"), name[1:], split_from=split.space.Name)
        ifcopenshell.api.root.remove_product(f, product=split.space)
        lines.append(f"  {label}: {', '.join(made)}")
    f.write(str(target))
    return "\n".join(lines)
