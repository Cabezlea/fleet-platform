"""Measure local STEP solids. Keep material and pricing independent of geometry."""
import argparse
import math
from dataclasses import dataclass
from pathlib import Path

from OCP.Bnd import Bnd_Box
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_Reader
from OCP.TopAbs import TopAbs_SOLID, TopAbs_COMPOUND, TopAbs_COMPSOLID
from OCP.TopoDS import TopoDS_Iterator


@dataclass(frozen=True)
class SolidProperties:
    volume_mm3: float
    surface_area_mm2: float
    centroid_mm: tuple[float, float, float]
    bounding_size_mm: tuple[float, float, float]

    def mass_kg(self, density_kg_m3: float) -> float:
        if not math.isfinite(density_kg_m3) or density_kg_m3 <= 0:
            raise ValueError("Density must be positive and finite.")
        return self.volume_mm3 / 1_000_000_000 * density_kg_m3


def _solids(shape):
    if shape.ShapeType() == TopAbs_SOLID:
        yield shape
        return
    if shape.ShapeType() not in (TopAbs_COMPOUND, TopAbs_COMPSOLID):
        raise ValueError("Loose surfaces or curves detected. Export solids only.")
    children = TopoDS_Iterator(shape)
    while children.More():
        yield from _solids(children.Value())
        children.Next()


def _measure(solid) -> SolidProperties:
    if not BRepCheck_Analyzer(solid).IsValid():
        raise ValueError("Invalid solid geometry.")
    volume = GProp_GProps()
    surface = GProp_GProps()
    # Open CASCADE uses Mass() for the integral of volume or area at unit density.
    BRepGProp.VolumeProperties_s(solid, volume, OnlyClosed=True)
    BRepGProp.SurfaceProperties_s(solid, surface)
    bounds = Bnd_Box()
    BRepBndLib.AddOptimal_s(solid, bounds, False, False)
    if bounds.IsVoid() or bounds.IsOpen():
        raise ValueError("Solid has no finite bounding box.")
    xmin, ymin, zmin = bounds.CornerMin().Coord()
    xmax, ymax, zmax = bounds.CornerMax().Coord()
    size = (xmax - xmin, ymax - ymin, zmax - zmin)
    center = volume.CentreOfMass().Coord()
    for value in (volume.Mass(), surface.Mass(), *size):
        if not math.isfinite(value) or value <= 0:
            raise ValueError("Invalid dimensions, surface area or closed volume.")
    if not all(map(math.isfinite, center)):
        raise ValueError("Invalid centroid.")
    return SolidProperties(volume.Mass(), surface.Mass(), center, size)


def load_solids(path: str | Path):
    """Return each transferred solid separately, preserving assembly placements."""
    path = Path(path).expanduser()
    if not path.is_file():
        raise FileNotFoundError(path)
    reader = STEPControl_Reader()
    if reader.ReadFile(str(path)) != IFSelect_RetDone:
        raise ValueError("Unable to read STEP data.")
    reader.SetSystemLengthUnit(1.0)  # Output in millimeters
    roots = reader.NbRootsForTransfer()
    if not roots or reader.TransferRoots() != roots:
        raise ValueError("Incomplete STEP transfer.")
    shape = reader.OneShape()
    if shape.IsNull():
        raise ValueError("No geometry transferred.")
    bodies = tuple(_solids(shape))
    if not bodies:
        raise ValueError("No solid bodies found.")
    return bodies


def read_step(path: str | Path) -> tuple[SolidProperties, ...]:
    return tuple(_measure(solid) for solid in load_solids(path))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("--density-kg-m3", type=float, help="Uniform density for all solids")
    args = parser.parse_args()
    try:
        bodies = read_step(args.path)
        for number, body in enumerate(bodies, start=1):
            print(f"Solid {number} of {len(bodies)}")
            print(f"Volume: {body.volume_mm3:,.2f} mm³")
            print(f"Surface area: {body.surface_area_mm2:,.2f} mm²")
            for label, dimensions in (("Centroid", body.centroid_mm),
                                      ("Bounding size", body.bounding_size_mm)):
                print(label + " (X, Y, Z) mm: " + ", ".join(f"{x:.3f}" for x in dimensions))
            if args.density_kg_m3 is not None:
                print(f"Mass: {body.mass_kg(args.density_kg_m3) * 1000:,.2f} g")
    except (ValueError, OSError, RuntimeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
