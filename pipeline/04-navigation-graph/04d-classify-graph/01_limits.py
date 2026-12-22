"""04d step 1, limits: whether a class's body and abilities can use a link, from the link's own measures (O1).

A link is unusable for a class for the first of these that holds:
    lift         a lift link, and the class can't call a lift
    body         its clearance is under half the class's width plus the margin (00's margin, each side)
    stair        a stair link, and the class doesn't climb, or the riser is over its limit
    step         a step link with a rise over the class's step limit
The rise is stored without its sign, so a step is judged the same up and down (notebook, direction).

    rule(link, cls, margin) -> why the class can't use the link, or None
"""


def rule(e, cls, margin):
    """Why the class's body or abilities can't use link e (O1), or None."""
    _, _, _, kind, clearance, rise, _, _ = e
    if kind == "lift":
        return None if cls.get("lift_access") in ("api", "buttons") else "can't call a lift (no lift access)"
    need = cls["width"] / 2 + margin
    if clearance < need - 1e-9:
        return f"passage {2 * clearance:.2f} m < {2 * need:.2f} m"
    if kind == "stair":
        if not cls["climbs_stairs"]:
            return "doesn't climb stairs"
        if rise > cls["max_riser"] + 1e-3:
            return f"riser {rise:.3f} m > {cls['max_riser']:.3f} m"
    if kind == "step" and rise > cls["max_step"] + 1e-3:
        return f"step {rise:.2f} m > {cls['max_step']:.2f} m"
    return None
