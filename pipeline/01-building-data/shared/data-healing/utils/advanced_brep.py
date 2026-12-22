"""The tests for bodies TopologicPy can't read, so tessellation and validation always agree."""


def _body_items(product):
    """Every geometric item in the product's representations, including mapped items and both
    operands of every boolean, so a curved body inside a cut is found too."""
    rep = product.Representation
    if rep is None:
        return
    stack = list(rep.Representations)
    while stack:
        item = stack.pop()
        if item.is_a("IfcShapeRepresentation"):
            stack.extend(item.Items)
        elif item.is_a("IfcMappedItem"):
            stack.append(item.MappingSource.MappedRepresentation)
        else:
            yield item
            if item.is_a("IfcBooleanResult"):
                stack.extend([item.FirstOperand, item.SecondOperand])


def has_advanced_brep(product):
    """True if the product's body uses an IfcAdvancedBrep, which TopologicPy skips silently."""
    return any(item.is_a("IfcAdvancedBrep") for item in _body_items(product))


def has_boolean(product):
    """True if the product's body is cut by an IfcBooleanResult (IfcBooleanClippingResult included).

    TopologicPy 0.9.89 performs these cuts itself when it reads the file, and on Building K (2026-11-07)
    119 of them failed (walls trimmed at the top, beams, slabs): an operand that isn't a closed solid,
    or a TypeError in its own triangulation. One failure aborts IFC.NavigationModel, so step 03 dies.
    IfcOpenShell performs the cut reliably, so these bodies are tessellated too.
    """
    return any(item.is_a("IfcBooleanResult") for item in _body_items(product))
