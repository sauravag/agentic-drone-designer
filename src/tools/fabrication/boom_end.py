"""How a flat-sided pod holds its tail boom (SI), on the parts as cut: two bulkheads, `BM-1` and `BM-2`, in the tail
cone.

Their only hold on the pod is their edge, glued to the inner face of the balsa cover: they stand behind the crutch. The
tail pushes on the boom far behind them, so each pushes back with several times the tail's load, the more the closer
they stand together. The aft one is also taken to hold all of the boom's twist (the worst case; shared evenly it is
less).

The load is the tail boom's own strength check's (`tail_boom`): the tail's lift, the twist, and the weight of a motor on
the boom's end at the limit load factor. Not in it, because nothing here knows them: that motor's pull along the boom
and its torque, which are small beside the tail's (at most 19 N and 0.3 N m on the four Group 1 designs, pod-ends study
of 2026-12-24). A belly landing is `landing_checks`' question.

No other pod cures a boom end that fails: the mounts have to stand further apart, on a larger section. So the kit is not
ready to build, and the pod search hands that reason on."""

import math
from dataclasses import dataclass
from typing import Final, Optional, Sequence

from src.schemas.fabrication import FabricationSettings
from src.schemas.state import SizingOutput
from src.tools.aero_cad.components import PlacedComponent
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.fabrication import side_plate_tabs as tabs
from src.tools.fabrication.kit import KitPart
from src.tools.fabrication.side_plate_tabs import PEAK_SHEAR, TabCheck
from src.tools.fabrication.tail_boom import BoomTipMass, tail_boom_loads, tail_boom_push_n
from src.tools.fabrication.wood_basis import BALSA_ROLLING_SHEAR_PA, BALSA_SHEAR_PA

MOUNTS: Final[tuple[str, str]] = ("BM-1", "BM-2")
CRUISE_MOTOR_NAME: Final[str] = "cruise_motor"  # `fittings.CRUISE_MOTOR_NAME`, which imports this package's kit
CASE: Final[str] = "the tail's greatest load"
WALLS: Final[int] = 2  # the two sides of the cover carry a push up or down


@dataclass(frozen=True)
class BoomLoad:
    """What the tail boom does to its mounts, limit load: a push across it, its bending moment at the station `at_m`,
    ahead of the mounts, and its twist."""

    push_n: float
    moment_nm: float
    at_m: float
    torque_nm: float

    def moment_at(self, x_m: float) -> float:
        return self.moment_nm - self.push_n * (x_m - self.at_m)


def boom_load(sizing: SizingOutput, layout: AircraftLayout, components: Sequence[PlacedComponent],
              settings: FabricationSettings) -> BoomLoad:
    """None at all without a tail boom."""
    boom = layout.tail_boom
    if boom is None:
        return BoomLoad(0.0, 0.0, 0.0, 0.0)
    motor = next((c for c in components if c.name == CRUISE_MOTOR_NAME), None)
    has_tip = motor is not None and layout.propeller.is_pusher
    tip = BoomTipMass(motor.mass_kg, motor.center_m[0]) if motor is not None and has_tip else None
    moment_nm, torque_nm = tail_boom_loads(sizing, layout, settings, tip)
    return BoomLoad(tail_boom_push_n(sizing, layout, settings, tip), moment_nm, boom.x_start_m, torque_nm)


def _mount_checks(part: KitPart, push_n: float, torque_nm: float, layout: AircraftLayout,
                  settings: FabricationSettings) -> tuple[TabCheck, TabCheck]:
    """The mount's glued edge, pushed and twisted across the cover's grain, and the cover beside it."""
    factor, t = settings.safety_factor, settings.sheet_for(part.family).thickness_m
    size, edge_m = part.outline.bounding_box().size, part.outline.outer_wire().length
    glued_m2, arm_m = edge_m * t, 0.25 * (size.X + size.Y)  # the edge's mean distance from the middle
    glue_pa = push_n / glued_m2 + torque_nm / (glued_m2 * arm_m)
    cover_m = settings.fuselage_cover_thickness_m
    corner_m = layout.pod.section_at(part.location.position.X).corner_radius_m
    straight_m = min(size.X, size.Y) - 2.0 * corner_m  # of the walls that carry the push, whichever way it goes
    shear_pa = PEAK_SHEAR * push_n / (WALLS * straight_m * cover_m) + torque_nm / (2.0 * size.X * size.Y * cover_m)
    return (TabCheck(f"glue of the boom's mount {part.label} to the cover", factor * glue_pa / BALSA_ROLLING_SHEAR_PA,
                     CASE, push_n),
            TabCheck(f"cover of the tail cone beside {part.label}", factor * shear_pa / BALSA_SHEAR_PA, CASE, push_n))


def checks(parts: Sequence[KitPart], layout: AircraftLayout, load: BoomLoad,
           settings: FabricationSettings) -> tuple[TabCheck, ...]:
    """Both mounts of a kit's `parts`; none without a tail boom. A boom without its two known mounts is held by nothing
    this check knows, so it fails."""
    by_label = {part.label: part for part in parts}
    if layout.tail_boom is None:
        return ()
    missing = [label for label in MOUNTS if label not in by_label]
    if missing:
        return (TabCheck(f"{' and '.join(missing)}, which the kit does not have", math.inf, CASE, load.push_n),)
    fore, aft = (by_label[label] for label in MOUNTS)
    half_t = 0.5 * settings.sheet_for(fore.family).thickness_m
    at_fore, at_aft = (part.location.position.X + half_t for part in (fore, aft))
    span_m = at_aft - at_fore
    return (*_mount_checks(fore, abs(load.moment_at(at_aft)) / span_m, 0.0, layout, settings),
            *_mount_checks(aft, abs(load.moment_at(at_fore)) / span_m, load.torque_nm, layout, settings))


def fault(found: Sequence[TabCheck]) -> Optional[str]:
    """Why the kit does not hold its tail boom, in words for its build sheet; None when it does."""
    failing = sorted((check for check in found if not tabs.passes((check,))), key=lambda check: -check.ratio)
    if not failing:
        return None
    said = "; ".join(f"{check.name}, {check.ratio:.2f} times its limit" if math.isfinite(check.ratio) else check.name
                     for check in failing)
    return ("Do not build or fly this kit: the two bulkheads that hold its tail boom are too weak for the tail's load: "
            f"{said}")
