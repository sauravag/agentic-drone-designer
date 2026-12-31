"""What a belly landing does to a flat-sided foam aircraft (SI), followed from the ground to the pod: the runners
(`structures.flat_landing`), the backing over them (`belly_backing`), the glue to the pod's sides, and the pod itself.

**Loads.** The ground pushes with the runners' area times the foam's upper crush stress. The aircraft is taken as stiff:
it slows down and, because the runners stand behind its centre of mass, turns nose-down as well. So the tail and the
motor slow down harder than the middle, and the nose less hard (`_Motion`). All of the mass counts; a wing that bends
would relieve the pod a little.

**The pod** is its balsa cover alone, less what the hatches take out of its top, and the boards where they stand. The
crutch, the stringers and the wing's side plates are not counted on. Every ratio has the kit's safety factor in it.

**Not covered here:** the camera's mount, and the tail boom and its mounts. The battery's and the avionics' trays are
`slider_mounts`' question.
Nothing checks the boom's root yet, so the kit is not ready to build (`_boom_fault`).
"""

import dataclasses
import math
from dataclasses import dataclass
from typing import Final, Optional, Sequence

from src.schemas.fabrication import FabricationSettings
from src.schemas.state import SizingOutput
from src.tools.aero_cad.belly_landing import BELLY_ATTITUDE_DEG
from src.tools.aero_cad.components import PlacedComponent
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.fabrication import epp_kit
from src.tools.fabrication import side_plate_tabs as tabs
from src.tools.fabrication.belly_backing import CORNER_HEIGHT_M, CORNER_SHEETS, PANEL_SHEETS, Backed, Backing
from src.tools.fabrication.cover_doublers import flat_top_m
from src.tools.fabrication.foam_parts import runner_y_m
from src.tools.fabrication.hatch import Hatch
from src.tools.fabrication.kit import Kit
from src.tools.fabrication.kit_mass import kit_mass_entries, part_item
from src.tools.fabrication.load_case_basis import PLY_TENSILE_ALLOW_PA
from src.tools.fabrication.side_plate_tabs import BENDING_FACTOR, PEAK_SHEAR, TabCheck
from src.tools.fabrication.wood_basis import (BALSA_CRUSH_PA, BALSA_ROLLING_SHEAR_PA, BALSA_SHEAR_PA,
                                              BIRCH_FLAT_CRUSH_PA, BIRCH_PLY_BENDING_PA, BIRCH_PLY_OVER_BALSA,
                                              BIRCH_PLY_PLANAR_SHEAR_PA)
from src.tools.structures import flat_landing
from src.tools.structures.foam_impact import BELLY_SINK_MS, impact_energy_j
from src.units import G0, MM_PER_M

CASE: Final[str] = "a belly landing"
SIDES: Final[int] = 2
G_PER_KG: Final[float] = 1e3
SLICES: Final[int] = 4000  # of the pod's height, for its section
LOOKS: Final[int] = 80  # along the pod
Span = tuple[float, float]


@dataclass(frozen=True)
class LandingReport:
    """What the build sheet says of a belly landing. `checks`: every step from the runners to the pod."""

    checks: tuple[TabCheck, ...]
    peak_g: float  # of the whole aircraft, the greatest of all attitudes
    peaks_g: tuple[tuple[float, float], ...]  # (attitude in degrees, peak)
    boom_n: float  # what the tail, the motor and the boom pull down with, behind the boom's root
    boom_nm: float  # about the boom's root
    faults: tuple[str, ...]


@dataclass(frozen=True)
class _Mass:
    x_m: float
    kg: float
    own_kgm2: float  # about its own middle, pitching


@dataclass(frozen=True)
class _Motion:
    """A stiff aircraft pushed up by `force_n`, spread evenly over `runners_m`."""

    masses: tuple[_Mass, ...]
    force_n: float
    runners_m: Span

    @property
    def kg(self) -> float:
        return sum(m.kg for m in self.masses)

    @property
    def centre_m(self) -> float:
        return sum(m.kg * m.x_m for m in self.masses) / self.kg

    def at_ms2(self, x_m: float) -> float:
        """The deceleration at a station."""
        inertia = sum(m.own_kgm2 + m.kg * (m.x_m - self.centre_m) ** 2 for m in self.masses)
        turn = self.force_n * (0.5 * sum(self.runners_m) - self.centre_m) / inertia
        return self.force_n / self.kg + turn * (x_m - self.centre_m)

    def carried(self, x_m: float) -> tuple[float, float]:
        """(shear, bending moment) in the pod at a station, from what is ahead of it."""
        x0, x1 = self.runners_m
        pushed_m = min(max(x_m - x0, 0.0), x1 - x0)
        push = self.force_n * pushed_m / (x1 - x0)
        ahead = [(m.kg * self.at_ms2(m.x_m), x_m - m.x_m) for m in self.masses if m.x_m < x_m]
        turning = push * (x_m - x0 - 0.5 * pushed_m) - sum(n * arm for n, arm in ahead)
        return push - sum(n for n, _ in ahead), turning


def _masses(kit: Kit, sizing: SizingOutput, layout: AircraftLayout, components: Sequence[PlacedComponent],
            settings: FabricationSettings) -> tuple[_Mass, ...]:
    """The kit's parts and what is placed in it, where they are. The rest of the take-off mass (wiring and whatever is
    not placed) is spread along the pod."""
    items = [entry.item for entry in kit_mass_entries(kit, settings)] + [c.mass_item() for c in components]
    found = [_Mass(item.cg_m[0], item.mass_kg, item.inertia_kgm2[1][1]) for item in items if item.mass_kg > 0.0]
    rest, length = sizing.mtow_kg - sum(m.kg for m in found), layout.pod.length_m
    if rest <= 0.0:
        return tuple(found)
    return (*found, *(_Mass((k + 0.5) / LOOKS * length, rest / LOOKS, 0.0) for k in range(LOOKS)))


# ------------------------------------------------------------------------------------------- the pod's section ---
@dataclass(frozen=True)
class _Section:
    """The pod's own section as balsa: about its middle, the plywood boards counted as so much more balsa."""

    second_m4: float
    furthest_m: float
    board_m: float  # from the middle to the boards' far edge
    first_m3: float  # of the half above the middle
    walls_m: float  # how thick both sides are together where they are sheared most


def _opening_half_m(hatches: Sequence[Hatch], x_m: float) -> float:
    """The top lids' openings only (review-17d M11): a belly hatch (the steering servo's) is not taken off the top, and
    nor is it taken off the belly's section here: no kit has both a steering hatch and a belly landing's checks today
    (a belly lander has no nose wheel)."""
    return max((h.half_width_m for h in hatches if h.side > 0 and h.x0_m <= x_m <= h.x1_m), default=0.0)


def _section(layout: AircraftLayout, hatches: Sequence[Hatch], backing: Backing, x_m: float,
             settings: FabricationSettings) -> _Section:
    outer = layout.pod.section_at(x_m)
    inner, step = outer.inset(settings.fuselage_cover_thickness_m), 2.0 * outer.half_height_m / SLICES
    (b0, b1), sheet = backing.board_z_m, settings.sheet_for("plate").thickness_m
    has_boards = backing.boards_x_m[0] <= x_m <= backing.boards_x_m[1]
    gone = 2.0 * _opening_half_m(hatches, x_m)
    rows = []
    for k in range(SLICES):
        z = -outer.half_height_m + (k + 0.5) * step
        width = 2.0 * (outer.half_width_at(z) - inner.half_width_at(z))
        if z > inner.half_height_m:
            width = max(width - gone, 0.0)
        ply = SIDES * sheet * BIRCH_PLY_OVER_BALSA if has_boards and b0 <= z <= b1 else 0.0
        rows += [(z, (width + ply) * step, width + ply)]
    area = sum(a for _, a, _ in rows)
    middle = sum(z * a for z, a, _ in rows) / area
    near = min(rows, key=lambda row: abs(row[0] - middle))
    return _Section(sum(a * (z - middle) ** 2 for z, a, _ in rows), max(abs(z - middle) for z, a, _ in rows if a > 0.0),
                    max(abs(b0 - middle), abs(b1 - middle)) if has_boards else 0.0,
                    sum(a * (z - middle) for z, a, _ in rows if z > middle), near[2])


def _pod_checks(motion: _Motion, layout: AircraftLayout, hatches: Sequence[Hatch], backing: Backing,
                settings: FabricationSettings) -> list[TabCheck]:
    """The pod bent and sheared along its length, from where its full section starts to the runners' back end."""
    x0, x1 = layout.pod.constant_section_m[0], backing.runners_x_m[1]
    edges = [x for h in hatches for x in (h.x0_m, h.x1_m)]
    stations = sorted({x0 + k / LOOKS * (x1 - x0) for k in range(LOOKS + 1)} | {x for x in edges if x0 < x < x1})
    bent, sheared, boards = [], [], []
    for x in stations:
        shear, turning = motion.carried(x)
        s = _section(layout, hatches, backing, x, settings)
        bent += [(abs(turning) * s.furthest_m / s.second_m4 / BALSA_CRUSH_PA, abs(turning))]
        sheared += [(abs(shear) * s.first_m3 / (s.second_m4 * s.walls_m) / BALSA_SHEAR_PA, abs(shear))]
        boards += [(abs(turning) * s.board_m * BIRCH_PLY_OVER_BALSA / s.second_m4 / PLY_TENSILE_ALLOW_PA, abs(turning))]
    rows = (("pod bent along its length (N m)", bent), ("pod's sides sheared", sheared),
            ("boards bent with the pod (N m)", boards))
    return [TabCheck(name, settings.safety_factor * max(found)[0], CASE, max(found)[1]) for name, found in rows]


# ----------------------------------------------------------------------------------------------- the backing ---
def _backing_checks(motion: _Motion, layout: AircraftLayout, backing: Backing,
                    settings: FabricationSettings) -> list[TabCheck]:
    t, factor = settings.sheet_for("plate").thickness_m, settings.safety_factor
    y0, y1 = runner_y_m(layout.pod)
    line = flat_landing.EPP_UPPER_CRUSH_PA * (y1 - y0)  # N on each metre of a runner
    face, panel_t = backing.board_y_m[0], PANEL_SHEETS * t
    block_y = face - 0.5 * CORNER_SHEETS * t
    turned = line * (block_y - 0.5 * (y0 + y1))  # N m a metre, the same all the way between the two runners
    side_n = motion.force_n / SIDES

    def row(name: str, stress_pa: float, allowable_pa: float, load: float) -> TabCheck:
        return TabCheck(name, stress_pa * factor / allowable_pa, CASE, load)
    flat = flat_top_m(layout.pod)
    (bx0, bx1), long = backing.boards_x_m, backing.boards_x_m[1] - backing.boards_x_m[0]
    high = backing.board_z_m[1] + flat  # as far down as the pod's side is flat
    arm = 0.5 * sum(backing.runners_x_m) - 0.5 * (bx0 + bx1)
    polar = long * high * (long**2 + high**2) / 12.0
    glue = side_n / (long * high) + side_n * abs(arm) * 0.5 * math.hypot(long, high) / polar
    offset = 0.5 * CORNER_SHEETS * t
    depth = backing.board_z_m[1] - backing.board_z_m[0]
    # A section of the pod passes no more on than the pod's own shear there, so neither does a board in it.
    passed_n = max(abs(motion.carried(bx0 + k / LOOKS * long)[0]) for k in range(LOOKS + 1)) / SIDES
    ply_glue = min(BIRCH_PLY_PLANAR_SHEAR_PA, tabs.ply_glue_pa(settings))
    return [
        row("belly panel bent across the pod", BENDING_FACTOR * turned / panel_t**2, BIRCH_PLY_BENDING_PA, side_n),
        row("belly panel sheared between its plies", PEAK_SHEAR * line / panel_t, BIRCH_PLY_PLANAR_SHEAR_PA, side_n),
        row("corner blocks crushed by the panel", line / backing.corner_bearing_m, BIRCH_FLAT_CRUSH_PA, side_n),
        row("corner blocks' glue to the boards", line / CORNER_HEIGHT_M
            + BENDING_FACTOR * line * offset / CORNER_HEIGHT_M**2, ply_glue, side_n),
        row("boards sheared", PEAK_SHEAR * passed_n / (t * depth), settings.ply_shear_allow_pa, passed_n),
        row("boards' glue to the balsa sides", glue, BALSA_ROLLING_SHEAR_PA, side_n)]


# ----------------------------------------------------------------------------------------------- the report ---
def _boom_load(motion: _Motion, layout: AircraftLayout) -> tuple[float, float]:
    """(N, N m about its root) of what the tail boom holds up behind the pod."""
    if layout.tail_boom is None:
        return 0.0, 0.0
    root = layout.pod.length_m
    behind = [(m.kg * motion.at_ms2(m.x_m), m.x_m - root) for m in motion.masses if m.x_m > root]
    return sum(n for n, _ in behind), sum(n * arm for n, arm in behind)


def _boom_fault(boom_n: float, boom_nm: float) -> str:
    return ("Do not build or fly this kit: nothing has checked that its tail boom and the boom's mounts hold in a "
            f"belly landing. There the tail, the motor and the boom pull down with about {boom_n:.0f} N, {boom_nm:.0f} N "
            "m where the boom leaves the pod")


def _backing_fault(failing: Sequence[TabCheck], blocked: Sequence[str]) -> Optional[str]:
    reasons = [f"{c.name}, {c.ratio:.2f} times its limit" for c in sorted(failing, key=lambda c: -c.ratio)]
    reasons += [f"{', '.join(blocked)} where its plywood has to go"] if blocked else []
    if not reasons:
        return None
    return ("Do not build or fly this kit: what is behind the foam of its belly does not carry a landing: "
            f"{'; '.join(reasons)}")


def landing_report(kit: Kit, sizing: SizingOutput, layout: AircraftLayout, components: Sequence[PlacedComponent],
                   backing: Backing, blocked: Sequence[str], settings: FabricationSettings) -> LandingReport:
    """`blocked`: what stands where the backing goes (`belly_backing.in_the_way`)."""
    energy = impact_energy_j(sizing.mtow_kg, BELLY_SINK_MS)
    long = backing.runners_x_m[1] - backing.runners_x_m[0]
    weight = sizing.mtow_kg * G0
    peaks = tuple((a, flat_landing.peak_force_n(energy, long, a) / weight) for a in flat_landing.ATTITUDES_DEG)
    motion = _Motion(_masses(kit, sizing, layout, components, settings), max(g for _, g in peaks) * weight,
                     backing.runners_x_m)
    checks = (*_backing_checks(motion, layout, backing, settings),
              *_pod_checks(motion, layout, kit.hatches, backing, settings))
    boom_n, boom_nm = _boom_load(motion, layout)
    faults = (_backing_fault([c for c in checks if not tabs.passes((c,))], blocked),
              _boom_fault(boom_n, boom_nm) if boom_n > 0.0 else None)
    return LandingReport(checks, max(g for _, g in peaks), peaks, boom_n, boom_nm,
                         tuple(fault for fault in faults if fault is not None))


def no_backing_report(reason: str) -> LandingReport:
    return LandingReport((), 0.0, (), 0.0, 0.0,
                         (f"Do not build or fly this kit: nothing can stand behind the foam of its belly: {reason}",))


def _weights_note(kit: Kit, sizing: SizingOutput, backing: Backing, settings: FabricationSettings) -> str:
    foam = sum(part.mass_kg for part in kit.foam if part.kind in ("nose_block", "belly_pad"))
    wood, booked = sum(part_item(part, settings).mass_kg for part in backing.parts), epp_kit.booked_blocks_kg(sizing)
    foam_g, wood_g, booked_g = (kg * G_PER_KG for kg in (foam, wood, booked))
    return (f"Weight for the belly landing: the foam blocks {foam_g:.0f} g, for which sizing booked {booked_g:.0f} g, "
            f"and the plywood behind them {wood_g:.0f} g, which sizing does not book: {foam_g + wood_g - booked_g:+.0f} g in "
            "all. The aircraft's weight is counted with the kit's own")


def landing_notes(kit: Kit, sizing: SizingOutput, report: LandingReport, backing: Backing,
                  settings: FabricationSettings) -> tuple[str, ...]:
    """How the backing is built, how to land, and what it all weighs."""
    worst, (x0, x1) = max(report.checks, key=lambda c: c.ratio), (v * MM_PER_M for v in backing.runners_x_m)
    result = ("Every check of the way from the foam to the pod passes, the tightest" if tabs.passes(report.checks) else
              "Not every check of the way from the foam to the pod passes, the worst")
    return (
        "Belly backing: glue BK-R and BK-L flat against the inner faces of the pod's sides, under the crutch and in the "
        "notches of the lower formers; round their lower outer edges to the cover's corner. Glue the two sheets of each "
        "panel BP together, then the panel on the inner face of the belly and against the formers, and the blocks BC in "
        "the corners on it. The grain of the outer plies of every BP sheet must run ACROSS the pod, from one board to "
        "the other: with the grain along the pod it breaks. Check this before cutting, because the cutting plan may "
        f"turn the part. {result} at {worst.ratio:.2f} of its limit ({worst.name})",
        f"Belly landing: come down level to {BELLY_ATTITUDE_DEG:.0f}° nose-up. The two runners FB-RUN, x = {x0:.0f} to "
        f"{x1:.0f} mm, take the landing, about {report.peak_g:.0f} g at any of these attitudes. Higher nose-up the end "
        "of the tail boom touches first; far nose-down the nose block does. The strip FB-BELLY only keeps the ground off "
        "the cover. Not checked: a sideways skid, which can fold the runners; the nose coming down after the runners "
        "have stopped; the camera's mount. The battery's and the avionics' trays have a note of their own. The wing's "
        "joint is checked at half the peak, our own estimate of what a bending wing passes on. Look at all of these "
        "after every landing",
        _weights_note(kit, sizing, backing, settings))


def with_landing(kit: Kit, sizing: SizingOutput, layout: AircraftLayout, components: Sequence[PlacedComponent],
                 backed: Backed, settings: FabricationSettings) -> Kit:
    """The flat foam `kit` with its report on a belly landing and the notes on it, ahead of the others."""
    if backed.backing is None:
        return dataclasses.replace(kit, landing=no_backing_report(backed.reason))
    report = landing_report(kit, sizing, layout, components, backed.backing, backed.blocked, settings)
    notes = landing_notes(kit, sizing, report, backed.backing, settings)
    return dataclasses.replace(kit, landing=report, notes=(*notes, *kit.notes))
