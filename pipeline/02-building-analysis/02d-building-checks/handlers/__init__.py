"""Every building check, by feature id.

One folder per framework group (§2.1-2.5): horizontal, vertical, entrances, surfaces, services. In each,
one `<what>_handler.py` per feature, holding its `evaluate` and `CHECK`; `common.py` holds what two or
more of the group's handlers share; `__init__.py` lists the handlers in catalogue order, per
group. ALL joins the groups. Network features (P1, N3, N4, N2, N1) have no
handler: step 11 computes them.
"""

from handlers import entrances, horizontal, services, surfaces, vertical

GROUPS = (horizontal, vertical, entrances, surfaces, services)


def _all():
    out = {}
    for module in GROUPS:
        for check in module.CHECKS:
            if check.id in out:
                raise SystemExit(f"Two checks for {check.id}: {module.__name__} and an earlier group.")
            out[check.id] = check
    return out


ALL = _all()
