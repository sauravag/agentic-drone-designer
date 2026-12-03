"""A discrete part as a placed solid (the packer's unit), its overlap volume and the chin payload: the base that both
`components` (the propulsion and slider parts, collision checks) and `electrical.placement` (the named avionics)
build on, so neither imports the other's module to get it."""

import math
from dataclasses import dataclass, replace
from typing import Final, Literal

import build123d as bd

from src.schemas.components import SelectedBOM
from src.tools.aero_cad import mass_properties as mp
from src.tools.aero_cad.layout import NOSE_BAY_START_FRACTION, AircraftLayout  # noqa: F401  (re-exported)

COMPONENT_GAP_M: Final[float] = 0.01

Kind = Literal["box", "cylinder"]


@dataclass(frozen=True)
class PlacedComponent:
    name: str
    kind: Kind  # cylinders lie along x: size = (length, diameter, diameter)
    mass_kg: float
    size_m: tuple[float, float, float]
    center_m: tuple[float, float, float]
    is_internal: bool = True  # must sit inside the fuselage skin

    @property
    def x_min(self) -> float:
        return self.center_m[0] - self.size_m[0] / 2

    @property
    def x_max(self) -> float:
        return self.center_m[0] + self.size_m[0] / 2

    @property
    def radial_extent_m(self) -> float:
        """Largest distance from the fuselage axis to any point of the part's cross-section."""
        _, ly, lz = self.size_m
        offset: float = math.hypot(self.center_m[1], self.center_m[2])
        return offset + (ly / 2 if self.kind == "cylinder" else math.hypot(ly, lz) / 2)

    def at_x(self, x_center: float) -> "PlacedComponent":
        return replace(self, center_m=(x_center, self.center_m[1], self.center_m[2]))

    def solid(self) -> bd.Solid:
        lx, ly, lz = self.size_m
        if self.kind == "cylinder":
            plane = bd.Plane(origin=(self.x_min, self.center_m[1], self.center_m[2]), z_dir=(1, 0, 0))
            return bd.Solid.make_cylinder(ly / 2, lx, plane)
        corner = (self.x_min, self.center_m[1] - ly / 2, self.center_m[2] - lz / 2)
        return bd.Solid.make_box(lx, ly, lz, bd.Plane(origin=corner))

    def mass_item(self) -> mp.MassItem:
        if self.kind == "cylinder":
            return mp.cylinder_item(self.name, self.mass_kg, self.center_m, self.size_m[0], self.size_m[1])
        return mp.box_item(self.name, self.mass_kg, self.center_m, self.size_m)


def overlap_volume_m3(a: bd.Shape, b: bd.Shape) -> float:
    """Volume of `a ∩ b`. build123d returns a Shape, a ShapeList (possibly empty) or None."""
    common = a.intersect(b)
    if common is None:
        return 0.0
    shapes = common if isinstance(common, (list, tuple)) else [common]
    return float(sum(s.volume for s in shapes))


def payload(bom: SelectedBOM, layout: AircraftLayout) -> PlacedComponent:
    """The chin payload at the booked mass (ruling K-17), in its catalogue envelope."""
    p = bom.built_payload
    x: float = NOSE_BAY_START_FRACTION * layout.fuselage_length_m + p.length_m / 2
    z: float = -layout.fuselage_diameter_m / 2 + p.height_m / 2  # chin turret: flush with the belly
    return PlacedComponent("payload", "box", p.mass_kg, (p.length_m, p.width_m, p.height_m), (x, 0.0, z), False)
