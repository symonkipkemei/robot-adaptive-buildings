"""Heals the IFC: replaces IfcAdvancedBrep bodies with triangulated ones, so TopologicPy can read them.

TopologicPy's IFC reader (0.9.86) meshes IfcFacetedBrep but not IfcAdvancedBrep: faces bounded
by edge curves come out empty. Revit's IFC4 Design Transfer View exports most families that way
(Building C: 50 of 58 furniture items, 4 of 6 stair flights, 50 doors, 6 walls), so without this
step furniture is missing from the obstacles and the internal stairs from the navigation graph.

The permanent fix is in Revit: export with "Use only triangulation" (UseOnlyTriangulation = true).
Until the cases are re-exported, this script does the same with IfcOpenShell: each product whose
body contains an IfcAdvancedBrep gets a new body made of one IfcTriangulatedFaceSet, in the
product's own local coordinates. Everything else in the file is left as it is.

Bodies cut by an IfcBooleanResult (walls trimmed at the top, beams, slabs) and products with openings
(doors, windows) are tessellated the same way, so IfcOpenShell does every cut. TopologicPy 0.9.89 does
them itself when it reads the file, and on Building K (2026-11-07) 119 failed, most of them door and window
openings in plain extruded walls; one failure aborts IFC.NavigationModel (utils/advanced_brep.py).

The new mesh already has the product's openings cut into it, so its IfcRelVoidsElement links are
removed: left in place, TopologicPy cuts them again and aborts when it can't rebuild the mesh as a solid.

A product whose body comes back empty once its openings are cut gets its uncut body instead, and
is listed as such. Building K's wall #508 (2026-11-07): 13 flat faces and 2 B-spline faces triangulate
to 80 triangles, but subtracting its two door openings returns nothing. The uncut body is safe because
the IfcRelVoidsElement links stay in the file and TopologicPy's IFC.NavigationModel cuts openings from
their hosts itself, from this flat mesh.
"""

import time

import ifcopenshell
import ifcopenshell.geom
import ifcopenshell.util.shape
import ifcopenshell.util.unit

from utils.advanced_brep import has_advanced_brep, has_boolean


def tessellate(src, dst):
    f = ifcopenshell.open(src)
    settings = ifcopenshell.geom.settings()          # local coordinates: placement is kept
    uncut_settings = ifcopenshell.geom.settings()
    uncut_settings.set("disable-opening-subtractions", True)
    body_context = next(c for c in f.by_type("IfcGeometricRepresentationSubContext")
                        if c.ContextIdentifier == "Body")
    done, failed, uncut, unlinked = {}, [], [], 0
    for product in f.by_type("IfcProduct"):
        if product.is_a("IfcOpeningElement") or not (has_advanced_brep(product) or has_boolean(product) or getattr(product, "HasOpenings", None)):
            continue
        try:
            shape = ifcopenshell.geom.create_shape(settings, product)
            faces = ifcopenshell.util.shape.get_faces(shape.geometry).tolist()
            if not faces and getattr(product, "HasOpenings", None):
                # The opening cut failed silently on a curved body: keep the uncut body (see the docstring).
                shape = ifcopenshell.geom.create_shape(uncut_settings, product)
                faces = ifcopenshell.util.shape.get_faces(shape.geometry).tolist()
                if faces:
                    uncut.append((product.id(), product.is_a(), len(product.HasOpenings)))
        except Exception as error:                    # noqa: BLE001 - report and carry on
            failed.append((product.id(), product.is_a(), str(error)))
            continue
        verts = ifcopenshell.util.shape.get_vertices(shape.geometry).tolist()
        if not faces:
            failed.append((product.id(), product.is_a(), "no faces"))
            continue
        # IfcOpenShell returns metres; write back in the file's length unit.
        unit = ifcopenshell.util.unit.calculate_unit_scale(f)
        points = f.createIfcCartesianPointList3D([[c / unit for c in v] for v in verts])
        mesh = f.createIfcTriangulatedFaceSet(points, None, True, [[i + 1 for i in t] for t in faces], None)
        body = f.createIfcShapeRepresentation(body_context, "Body", "Tessellation", [mesh])
        others = [r for r in product.Representation.Representations if r.RepresentationIdentifier != "Body"]
        product.Representation.Representations = others + [body]
        if getattr(product, "HasOpenings", None) and not (uncut and uncut[-1][0] == product.id()):
            # The openings are already cut into this mesh. Left linked, TopologicPy cuts them again, has
            # to rebuild the mesh as a closed solid first, can't, and aborts the read (Building K, 0.9.89).
            # Doors keep their IfcRelFillsElement link to the opening; no step reads the host link.
            for relation in list(product.HasOpenings):
                f.remove(relation)
            unlinked += 1
        done[product.is_a()] = done.get(product.is_a(), 0) + 1
    f.write(dst)
    return done, failed, uncut, unlinked


def heal(source, target):
    """Writes the healed file to target; returns a line saying what was replaced, then any uncut bodies and failures."""
    t = time.time()
    done, failed, uncut, unlinked = tessellate(str(source), str(target))
    lines = ([f"tessellated in {time.time() - t:.0f} s: {done}",
              f"  {unlinked} product(s) with their openings cut into the mesh, unlinked from them"]
             + [f"  uncut: {pid} {kind}, {n} opening(s) left for TopologicPy to cut" for pid, kind, n in uncut]
             + [f"  failed: {row}" for row in failed])
    return "\n".join(lines)
