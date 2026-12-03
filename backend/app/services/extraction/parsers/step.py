"""
STEP -> JSON geometry summary for Gemini, using OpenCascade (cadquery-ocp-novtk).

A STEP file is a 3D model: it normally has no title block, tolerances or notes,
only geometry. The summary therefore gives Gemini what geometry can tell it:
part name, units, overall size, and cylindrical / conical / toroidal faces
grouped by size (holes, bosses, countersinks, fillets) so it can list features
and their main dimensions.
"""

import re
import tempfile
from collections import Counter
from pathlib import Path

from app.services.extraction.errors import CadParseError

_PRODUCT = re.compile(rb"PRODUCT\s*\(\s*'([^']*)'")
_MILLI = re.compile(rb"SI_UNIT\s*\(\s*\.MILLI\.\s*,\s*\.METRE\.\s*\)")
_INCH = re.compile(rb"CONVERSION_BASED_UNIT\s*\(\s*'INCH'", re.IGNORECASE)


def _header_info(data: bytes) -> dict:
    names = [n.decode("latin-1").strip() for n in _PRODUCT.findall(data[:2_000_000])]
    units = "mm" if _MILLI.search(data) else "inch" if _INCH.search(data) else "unknown"
    return {"product_names": sorted({n for n in names if n})[:20], "units": units}


def summarize_step_bytes(data: bytes) -> dict:
    """Parse STEP bytes. Raises CadParseError if OpenCascade can't read a shape."""
    # Imported here: OpenCascade is heavy and only needed for STEP uploads.
    from OCP.Bnd import Bnd_Box
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.BRepBndLib import BRepBndLib
    from OCP.GeomAbs import GeomAbs_Cone, GeomAbs_Cylinder, GeomAbs_Plane, GeomAbs_Torus
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.STEPControl import STEPControl_Reader
    from OCP.TopAbs import TopAbs_FACE, TopAbs_SOLID
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS

    with tempfile.TemporaryDirectory(prefix="c2p_step_") as tmp:
        path = Path(tmp, "input.step")
        path.write_bytes(data)
        reader = STEPControl_Reader()
        if reader.ReadFile(str(path)) != IFSelect_RetDone:
            raise CadParseError("Could not read STEP file (invalid or unsupported content)")
        reader.TransferRoots()
        shape = reader.OneShape()

    if shape is None or shape.IsNull():
        raise CadParseError("STEP file contains no readable geometry")

    solids = 0
    exp = TopExp_Explorer(shape, TopAbs_SOLID)
    while exp.More():
        solids += 1
        exp.Next()

    planes = 0
    cylinders: Counter = Counter()
    cones: Counter = Counter()
    tori: Counter = Counter()
    exp = TopExp_Explorer(shape, TopAbs_FACE)
    while exp.More():
        surf = BRepAdaptor_Surface(TopoDS.Face(exp.Current()))
        kind = surf.GetType()
        if kind == GeomAbs_Plane:
            planes += 1
        elif kind == GeomAbs_Cylinder:
            cylinders[round(2 * surf.Cylinder().Radius(), 4)] += 1
        elif kind == GeomAbs_Cone:
            cones[round(abs(surf.Cone().SemiAngle()) * 2 * 180 / 3.141592653589793, 2)] += 1
        elif kind == GeomAbs_Torus:
            tori[round(surf.Torus().MinorRadius(), 4)] += 1
        exp.Next()

    bb = Bnd_Box()
    BRepBndLib.Add_s(shape, bb)
    lo, hi = bb.CornerMin(), bb.CornerMax()

    return {
        "source_format": "STEP (3D model: no title block, tolerances or notes expected)",
        **_header_info(data),
        "solids": solids,
        "bounding_box": {
            "x": round(hi.X() - lo.X(), 4),
            "y": round(hi.Y() - lo.Y(), 4),
            "z": round(hi.Z() - lo.Z(), 4),
        },
        "planar_faces": planes,
        "cylindrical_faces": [{"diameter": d, "faces": n} for d, n in sorted(cylinders.items())],
        "conical_faces": [{"included_angle_deg": a, "faces": n} for a, n in sorted(cones.items())],
        "toroidal_faces": [{"minor_radius": r, "faces": n} for r, n in sorted(tori.items())],
    }
