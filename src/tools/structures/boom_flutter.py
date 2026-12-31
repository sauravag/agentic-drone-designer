"""A rough estimate of flutter of a stiff tail on its flexible boom (SI). A flat kit's sheet gives it beside the words
that it has not been checked (`boom_words`); no design passes or fails by it.

**The method.** The pod and the wing stand still. The boom is a row of beam elements that bend up and down and sideways,
held at the tail cone's mount by an angular spring, the root's stiffness (`fabrication.boom_stiffness.RootStiffness`):
the two are in series. It twists in one shape: the root's give, then evenly along the boom to the tail. Everything the
boom carries is a mass at its own place, above or beside the boom's axis too, which ties twist to sideways bending.
The tail is rigid. Each panel lifts by strip theory without delay (quasi-steady): in proportion to the angle that the
boom's slope and its own speed give it, taken at three quarters of the chord, the force acting at a quarter; what a
turning panel feels besides, by thin-aerofoil theory, acts at three quarters. The structure damps each swing by
OWN_DAMPING. The flutter speed is the lowest at which a swing of this system grows.

**How far to trust it.** Against closed forms for simple booms it is right (its tests). For a real tail it is an order
of magnitude, not a margin: no wind-tunnel or flight result for a boom of this size was found to hold it against, the
lag of the lift is left out, and so are the pod's and the wing's own movement, the propeller's wash, and slack. **It
cannot see the commonest flutter of a small tail, a control surface that flaps because its balance point lies behind
its hinge or its linkage is loose.** Take a result under twice the speed asked for as not shown to be safe."""

import math
from dataclasses import dataclass
from typing import Final, Optional, Sequence

import numpy as np
from scipy.linalg import eigh

from src.schemas.fabrication import FabricationSettings, TubeStock
from src.tools.aero_cad.layout import AircraftLayout, PlacedTailSurface
from src.tools.aero_cad.mass_properties import MassItem
from src.tools.fabrication.boom_loads import WIRES_KG_M
from src.tools.fabrication.boom_stiffness import RootStiffness
from src.tools.sizing.aero_model import helmbold_lift_slope

BOOM_LABEL: Final[str] = "TB-1"  # `boom_parts`
ELEMENTS: Final[int] = 16
FASTEST_MS: Final[float] = 200.0  # nothing faster is looked at
SPEED_STEP_MS: Final[float] = 1.0
OWN_DAMPING: Final[float] = 0.01
OWN_DAMPING_BASIS: Final[str] = (
    "stand-in, 2026-12-25, of the critical damping: low for a glued wood and carbon structure")
HIGHEST_HZ: Final[float] = 1000.0  # faster swings belong to the elements, not the boom
AFT: Final[float] = 0.5  # of the chord: three quarters of it, from the quarter-chord point
TURNING: Final[float] = 0.25  # of chord and lift slope: pi c / 2 for the thin aerofoil's 2 pi
_PER_NODE: Final[int] = 4  # v, dv/dx, w, dw/dx


@dataclass(frozen=True)
class FlexibleBoom:
    """The free boom behind the tail cone's mount at `at_m`: its bending and twisting stiffness, mass a metre and the
    root's two springs."""

    at_m: float
    end_m: float
    bending_nm2: float
    twist_nm2: float
    kg_m: float
    root_bending_nm_rad: float
    root_twist_nm_rad: float


@dataclass(frozen=True)
class TailPanel:
    """One rigid panel: its aerodynamic centre (from the boom's axis across and up), the way its lift acts, its area,
    mean chord and lift slope per radian."""

    x_m: float
    y_m: float
    z_m: float
    normal: tuple[float, float]  # (across, up)
    area_m2: float
    chord_m: float
    slope_per_rad: float


@dataclass(frozen=True)
class BoomFlutter:
    """`speed_ms`: None when nothing grows up to FASTEST_MS; `hz`: of the swing that grows. `still_hz`: the slowest four
    swings on the ground. `lift_kept`: at the speed asked for, the share of the tail's pitching effect that the boom's
    bend leaves when nothing swings."""

    speed_ms: Optional[float]
    hz: Optional[float]
    still_hz: tuple[float, ...]
    lift_kept: float


def flexible_boom(layout: AircraftLayout, tube: TubeStock, root: RootStiffness,
                  settings: FabricationSettings) -> FlexibleBoom:
    """The free boom of a kit, a pusher's motor wires in it."""
    boom = layout.tail_boom
    if boom is None:
        raise ValueError("no tail boom to swing")
    second, wires = tube.second_moment_m4, WIRES_KG_M if layout.propeller.is_pusher else 0.0
    return FlexibleBoom(root.at_m, boom.x_end_m, settings.carbon_modulus_pa * second,
                        settings.carbon_shear_modulus_pa * 2.0 * second,
                        tube.area_m2 * settings.carbon_density_kg_m3 + wires, root.bending_nm_rad, root.twist_nm_rad)


def tail_panels_of(surfaces: Sequence[PlacedTailSurface], boom_z_m: float) -> tuple[TailPanel, ...]:
    found = []
    for surface in surfaces:
        plan, lean = surface.planform, math.radians(surface.dihedral_deg)
        sides = (1.0, -1.0) if plan.is_symmetric else (1.0,)
        span = plan.semi_span_m * len(sides)
        slope = helmbold_lift_slope(span**2 / plan.area_m2)
        out, root = plan.y_mac_m, plan.z_root_m - boom_z_m
        found += [TailPanel(plan.x_ac_m, side * out * math.cos(lean), root + out * math.sin(lean),
                            (-side * math.sin(lean), math.cos(lean)), plan.area_m2 / len(sides), plan.mac_m, slope)
                  for side in sides]
    return tuple(found)


class _System:
    """Stiffness and mass on the free movements: v, v', w, w' of every node but the first one's v and w, then the tail's
    twist."""

    def __init__(self, boom: FlexibleBoom, masses: Sequence[MassItem], panels: Sequence[TailPanel]) -> None:
        carried = [m for m in masses if m.cg_m[0] > boom.at_m and m.mass_kg > 0.0 and m.name != BOOM_LABEL]
        end = max([boom.end_m, *(p.x_m for p in panels), *(m.cg_m[0] for m in carried)])
        self.x = np.linspace(boom.at_m, end, ELEMENTS + 1)
        self.boom, self.size = boom, _PER_NODE * len(self.x) + 1
        self.tail_m = min(p.x_m for p in panels) if panels else boom.end_m
        free = (self.tail_m - boom.at_m) / boom.twist_nm2
        self.twist_nm_rad = 1.0 / (1.0 / boom.root_twist_nm_rad + free)
        self.stiff, self.mass = np.zeros((self.size, self.size)), np.zeros((self.size, self.size))
        self._beam()
        for item in carried:
            self._carry(item)
        self.free = [i for i in range(self.size) if i not in (0, 2)]

    def _beam(self) -> None:
        boom = self.boom
        for e, (a, b) in enumerate(zip(self.x, self.x[1:])):
            n = b - a
            k = boom.bending_nm2 / n**3 * np.array([[12, 6 * n, -12, 6 * n], [6 * n, 4 * n * n, -6 * n, 2 * n * n],
                                                    [-12, -6 * n, 12, -6 * n], [6 * n, 2 * n * n, -6 * n, 4 * n * n]])
            m = boom.kg_m * n / 420.0 * np.array(
                [[156, 22 * n, 54, -13 * n], [22 * n, 4 * n * n, 13 * n, -3 * n * n], [54, 13 * n, 156, -22 * n],
                 [-13 * n, -3 * n * n, -22 * n, 4 * n * n]])
            for way in (0, 2):
                at = [_PER_NODE * e + way, _PER_NODE * e + way + 1, _PER_NODE * (e + 1) + way,
                      _PER_NODE * (e + 1) + way + 1]
                self.stiff[np.ix_(at, at)] += k
                self.mass[np.ix_(at, at)] += m
        for way in (1, 3):
            self.stiff[way, way] += boom.root_bending_nm_rad
        self.stiff[-1, -1] += self.twist_nm_rad

    def _twisted(self, x_m: float) -> float:
        """The twist at a station over the tail's."""
        way = min(x_m, self.tail_m) - self.boom.at_m
        return self.twist_nm_rad * (1.0 / self.boom.root_twist_nm_rad + max(way, 0.0) / self.boom.twist_nm2)

    def _line(self, x_m: float) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """(across, up, slope across, slope up) of the boom's axis at a station, as rows over all movements: the cubic
        between the two nodes beside it."""
        e = min(max(int(np.searchsorted(self.x, x_m)) - 1, 0), len(self.x) - 2)
        n = self.x[e + 1] - self.x[e]
        t = (x_m - self.x[e]) / n
        place = (1 - 3 * t**2 + 2 * t**3, n * (t - 2 * t**2 + t**3), 3 * t**2 - 2 * t**3, n * (t**3 - t**2))
        slope = (6 * (t**2 - t) / n, 1 - 4 * t + 3 * t**2, 6 * (t - t**2) / n, 3 * t**2 - 2 * t)
        rows = [np.zeros(self.size) for _ in range(4)]
        for row, way, shape in zip(rows, (0, 2, 0, 2), (place, place, slope, slope)):
            first = _PER_NODE * e + way
            row[[first, first + 1, first + _PER_NODE, first + _PER_NODE + 1]] = shape
        return rows[0], rows[1], rows[2], rows[3]

    def moves(self, x_m: float, y_m: float, z_m: float) -> tuple[np.ndarray, np.ndarray]:
        """(across, up) of a point beside the boom's axis."""
        across, up, _, _ = self._line(x_m)
        across[-1], up[-1] = -z_m * self._twisted(x_m), y_m * self._twisted(x_m)
        return across, up

    def felt(self, p: TailPanel) -> tuple[np.ndarray, np.ndarray]:
        """(movement, slope) of a panel's aerodynamic centre square to it."""
        across, up = self.moves(p.x_m, p.y_m, p.z_m)
        _, _, sideways, upwards = self._line(p.x_m)
        return p.normal[0] * across + p.normal[1] * up, p.normal[0] * sideways + p.normal[1] * upwards

    def _carry(self, item: MassItem) -> None:
        x, y, z = item.cg_m
        for row in self.moves(x, y, z):
            self.mass += item.mass_kg * np.outer(row, row)
        inertia, (_, _, sideways, upwards) = item.inertia_kgm2, self._line(x)
        self.mass += inertia[2][2] * np.outer(sideways, sideways) + inertia[1][1] * np.outer(upwards, upwards)
        self.mass[-1, -1] += inertia[0][0] * self._twisted(x) ** 2

    def air(self, panels: Sequence[TailPanel]) -> tuple[np.ndarray, np.ndarray]:
        """(stiffness, damping) of the air, each for one unit of dynamic pressure, the second also over the speed."""
        stiff, damp = np.zeros_like(self.stiff), np.zeros_like(self.stiff)
        for p in panels:
            moved, sloped = self.felt(p)
            lift = p.area_m2 * p.slope_per_rad
            stiff += lift * np.outer(moved, sloped)
            behind = moved + AFT * p.chord_m * sloped  # of the point at three quarters of the chord
            damp += lift * (np.outer(moved, behind) + TURNING * p.chord_m * np.outer(behind, sloped))
        return stiff, damp


def _own_swings(stiff: np.ndarray, mass: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(each swing's radians a second, slowest first; its shape for one unit of mass) up to HIGHEST_HZ."""
    periods, shapes = eigh(mass, stiff)  # a movement without mass has no period
    kept = [k for k in range(len(periods))[::-1] if periods[k] > (math.tau * HIGHEST_HZ) ** -2]
    omega = 1.0 / np.sqrt(periods[kept])
    return omega, shapes[:, kept] * omega


def _swings(stiff: np.ndarray, damp: np.ndarray) -> np.ndarray:
    n = len(stiff)
    return np.linalg.eigvals(np.block([[np.zeros((n, n)), np.eye(n)], [-stiff, -damp]]))


def boom_flutter(boom: FlexibleBoom, masses: Sequence[MassItem], panels: Sequence[TailPanel], density_kg_m3: float,
                 asked_ms: float) -> BoomFlutter:
    """`masses`: all of the aircraft's; those behind the mount count, but for the boom's own tube (BOOM_LABEL), which
    `boom` has already."""
    system = _System(boom, masses, panels)
    keep = np.ix_(system.free, system.free)
    omega, shapes = _own_swings(system.stiff[keep], system.mass[keep])
    air_stiff, air_damp = (shapes.T @ matrix[keep] @ shapes for matrix in system.air(panels))
    hertz = [float(o) / math.tau for o in omega[:4]]
    found: Optional[tuple[float, float]] = None
    for speed in np.arange(SPEED_STEP_MS, FASTEST_MS + SPEED_STEP_MS, SPEED_STEP_MS):
        q = 0.5 * density_kg_m3 * speed**2
        swings = _swings(np.diag(omega**2) + q * air_stiff,
                         np.diag(2.0 * OWN_DAMPING * omega) + q / speed * air_damp)
        worst = swings[int(np.argmax(swings.real))]
        if worst.real > 0.0:
            found = float(speed), abs(worst.imag) / math.tau
            break
    return BoomFlutter(found[0] if found else None, found[1] if found else None, tuple(hertz),
                       _lift_kept(system, panels, 0.5 * density_kg_m3 * asked_ms**2))


def _lift_kept(system: _System, panels: Sequence[TailPanel], q_pa: float) -> float:
    """The tail's upward lift for a small turn of the whole aircraft, over that of the same tail on a stiff boom."""
    keep = np.ix_(system.free, system.free)
    push, rigid = np.zeros(system.size), 0.0
    for p in panels:
        lift = q_pa * p.area_m2 * p.slope_per_rad * p.normal[1]
        push += lift * system.felt(p)[0]
        rigid += lift * p.normal[1]
    if rigid <= 0.0:
        return 1.0
    air, _ = system.air(panels)
    bent = np.linalg.solve(system.stiff[keep] + q_pa * air[keep], push[system.free])
    whole = np.zeros(system.size)
    whole[system.free] = bent
    lost = sum(q_pa * p.area_m2 * p.slope_per_rad * p.normal[1] * float(system.felt(p)[1] @ whole) for p in panels)
    return float((rigid - lost) / rigid)
