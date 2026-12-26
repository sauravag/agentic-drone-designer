"""The longer pod a balance search asks for (pod and boom plan Task 13b; the plan's ruling 15: a design that does not
balance gets a longer pod, not a shorter arm).

When the CAD balance search (`build.balance_design`) ends on a flat pod without a wing station that balances and builds
its kit (or, for a design the kit does not cover, without one that balances), the pod is lengthened once and the search
runs again. The arm is not touched. How much (`longer_pod_m`):
- where a station balances and its kit was refused because the wing box ran off the pod's full section
  (`flat_box.WingBoxOffSection`), the length at which the box ends where the full section ends, at the foremost such
  station: the box's end behind the root's leading edge / (FULL_SECTION_END - station), the wing's leading edge standing
  at the station's share of the pod's length;
- else, where the battery stands behind the wing box at the station nearest the band from aft and the stations behind it
  have no slot for it (the controller's ruling of 2026-12-26, from g1_vtail), the length at which its slot behind the
  box reaches the tail boom's start (`layouts.tail_boom_root_m`) at the station where the margin, climbing as it climbs
  between the two nearest such stations, reaches the band's minimum: the battery needs its place behind the leading
  edge, its length and a component gap there. Behind the box, the battery's forward stop is the box's aft former,
  which moves with the wing, so the CG shortfall below cannot help, and a design with a slot everywhere is not
  lengthened (its note says so);
- else, where the centre of gravity stands behind the static margin's band at some station, the length that brings it
  to the band's target at the station nearest the band: that CG shortfall x the total mass / the battery's mass, the
  battery moving forward by that much relative to the wing;
at most POD_LENGTH_RETRY_CAP x the kit pod search's own length. A pod as long as that already, or a design whose
centre of gravity is ahead of the band wherever it was searched, gets none: a longer pod moves the wing aft of the
nose's parts, which cures a centre of gravity too far aft only.
"""

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final, Optional, Sequence

from src.tools.clearances import COMPONENT_GAP_M
from src.tools.electrical.placement import BATTERY_NAME
from src.tools.fabrication.flat_box import WingBoxOffSection
from src.tools.fabrication.kit_pod import POD_DIAMETER_TOLERANCE_M
from src.tools.sizing.layouts import SPAR_CHORD_STATION, tail_boom_root_m
from src.tools.sizing.pod_shape import POD_PROFILE, PodShape
from src.units import MM_PER_M

if TYPE_CHECKING:  # the search's designs (`build` imports this module)
    from src.tools.aero_cad.build import BalancedDesign

POD_LENGTH_RETRIES: Final[int] = 1
POD_LENGTH_RETRY_CAP: Final[float] = 1.25
POD_LENGTH_RETRY_BASIS: Final[str] = (
    "controller's call, 2026-12-22 (pod and boom plan Task 13b, ruling 15): a design that does not balance gets a "
    "longer pod, at most 25 % longer, once; Task 17 compares the shorter arm for the user")
FULL_SECTION_END: Final[float] = POD_PROFILE[2][0]  # 0.80: where a pod's full section ends, as a share of its length


def _battery_kg(design: "BalancedDesign") -> float:
    return math.fsum(part.mass_kg for part in design.packing.components if part.name == BATTERY_NAME)


def _off_section(design: "BalancedDesign") -> Optional[WingBoxOffSection]:
    """Why a balanced station's kit was refused, when it was refused for a wing box off the full section."""
    refusal = design.packing.kit_refusal
    balanced_without_kit = design.packing.is_balanced and design.packing.kit is None
    return refusal if balanced_without_kit and isinstance(refusal, WingBoxOffSection) else None


def _for_the_wing_box(designs: Sequence["BalancedDesign"]) -> Optional[tuple[float, str]]:
    """The length at which the wing box of the foremost balanced station refused for it stands on the full section."""
    refused = [design for design in designs if _off_section(design) is not None]
    if not refused:
        return None
    design = min(refused, key=lambda d: d.layout.wing_station)
    station, box = design.layout.wing_station, _off_section(design)
    assert box is not None
    behind_m = box.aft_m - design.layout.wing.x_le_root_m
    why = (f"the long tail puts the wing where its side plates would run into the tail cone: at station "
           f"{station:.3f}, where it balances, the wing box ends {behind_m * MM_PER_M:.0f} mm behind the root's "
           f"leading edge, past the full section's end at {FULL_SECTION_END:.2f} of the pod")
    return behind_m / (FULL_SECTION_END - station), why


def _for_the_cg(designs: Sequence["BalancedDesign"]) -> Optional[tuple[float, str]]:
    """The length that brings the centre of gravity to the band's target at the station nearest the band from aft."""
    behind = [design for design in designs if design.packing.static_margin < design.packing.band.minimum
              and _battery_kg(design) > 0.0]
    if not behind:
        return None
    design = max(behind, key=lambda d: d.packing.static_margin)
    packing, station = design.packing, design.layout.wing_station
    shortfall_m = (packing.band.target - packing.static_margin) * design.layout.wing.mac_m
    battery_kg, total_kg = _battery_kg(design), packing.mass.mass_kg
    extra_m = shortfall_m * total_kg / battery_kg
    kit = " with a kit" if any(d.packing.is_balanced for d in designs) else ""
    why = (f"no wing station balanced{kit}; at station {station:.3f} the centre of gravity stands "
           f"{shortfall_m * MM_PER_M:.0f} mm behind where the static margin's target ({packing.band.target:.2f}) wants "
           f"it, and the battery ({battery_kg:.3f} of {total_kg:.3f} kg) brings it there from "
           f"{extra_m * MM_PER_M:.0f} mm further forward")
    return design.layout.fuselage_length_m + extra_m, why


@dataclass(frozen=True)
class PodLengthAsk:
    """The pod length the search asks for and why; `length_m` None with a reason: none, and why not."""

    length_m: Optional[float] = None
    reason: Optional[str] = None


def _is_behind_the_box(design: "BalancedDesign") -> bool:
    """The battery's centre stands behind the wing spar's axis, in the wing box or behind it, where its forward stop is
    the box's aft former."""
    battery = next((part for part in design.packing.components if part.name == BATTERY_NAME), None)
    wing = design.layout.wing
    return battery is not None and battery.center_m[0] > wing.x_le_root_m + SPAR_CHORD_STATION * wing.root_chord_m


def _behind_below_band(designs: Sequence["BalancedDesign"]) -> list["BalancedDesign"]:
    return sorted((d for d in designs if d.packing.static_margin < d.packing.band.minimum and _is_behind_the_box(d)),
                  key=lambda d: d.layout.wing_station)


def _balances_at(designs: Sequence["BalancedDesign"]) -> Optional[float]:
    """The station where the margin reaches the band's minimum, climbing as it climbs between the two aftmost stations
    too far aft with the battery behind the box; None without two such stations or with a margin that does not climb."""
    below = _behind_below_band(designs)
    if len(below) < 2:
        return None
    (a, b) = below[-2:]
    slope = (b.packing.static_margin - a.packing.static_margin) / (b.layout.wing_station - a.layout.wing_station)
    if slope <= 0.0:
        return None
    return b.layout.wing_station + (b.packing.band.minimum - b.packing.static_margin) / slope


def _for_the_slot(designs: Sequence["BalancedDesign"], no_slot: Sequence[float]) -> Optional[tuple[float, str]]:
    """The length at which the battery's slot behind the wing box reaches the tail boom's start where the aircraft
    balances, when the stations between the nearest one too far aft and the next one packed had no slot."""
    below, station = _behind_below_band(designs), _balances_at(designs)
    if not below or station is None:
        return None
    last = below[-1]
    after = min((d.layout.wing_station for d in designs if d.layout.wing_station > last.layout.wing_station),
                default=1.0)
    if not any(last.layout.wing_station < s < after for s in no_slot) or station >= after:
        return None
    battery = next(part for part in last.packing.components if part.name == BATTERY_NAME)
    slot_m = battery.x_max - last.layout.wing.x_le_root_m + COMPONENT_GAP_M  # its place, length and gap to the boom
    pod = last.layout.pod
    mount_m = FULL_SECTION_END * pod.length_m - tail_boom_root_m(pod)  # the boom's start ahead of the section's end
    why = ("the battery needs room behind the wing box at the station where the aircraft balances: about "
           f"{station:.3f}, where it needs {slot_m * MM_PER_M:.0f} mm behind the wing's leading edge before the tail "
           "boom starts")
    return (slot_m + mount_m) / (FULL_SECTION_END - station), why


def _lengthened(found: tuple[float, str], now_m: float, cap_m: float) -> Optional[PodLengthAsk]:
    length_m = min(found[0], cap_m)
    if length_m <= now_m + POD_DIAMETER_TOLERANCE_M:
        return None
    capped = f" (the most, x{POD_LENGTH_RETRY_CAP:g})" if found[0] > cap_m else ""
    return PodLengthAsk(length_m, f"pod lengthened from {now_m * MM_PER_M:.0f} to {length_m * MM_PER_M:.0f} mm"
                                  f"{capped}: {found[1]}")


def pod_length_ask(search: Sequence[Optional["BalancedDesign"]], pod: PodShape,
                   no_slot: Sequence[float] = ()) -> PodLengthAsk:
    """The pod length the search's designs ask for, and why (module docstring); none when a station balances and
    builds its kit, when no case asks for a longer pod, or when the pod is as long as POD_LENGTH_RETRY_CAP x `pod`'s
    (the kit pod search's own) already. `search`: the designs of every station searched (None where none was packed);
    `no_slot`: the stations that had no slot for the battery and the avionics bay."""
    designs = [design for design in search if design is not None]
    if not designs or any(d.packing.is_balanced and d.packing.kit is not None for d in designs):
        return PodLengthAsk()
    now_m = max(design.layout.fuselage_length_m for design in designs)
    cap_m = POD_LENGTH_RETRY_CAP * pod.length_m
    found = _for_the_wing_box(designs) or _for_the_slot(designs, no_slot)
    if found is not None:
        return _lengthened(found, now_m, cap_m) or PodLengthAsk()
    behind = [d for d in designs if d.packing.static_margin < d.packing.band.minimum]
    if behind and _is_behind_the_box(max(behind, key=lambda d: d.packing.static_margin)):
        return PodLengthAsk(None, f"pod kept at {now_m * MM_PER_M:.0f} mm: the battery stands behind the wing box, "
                                  "whose aft former is its forward stop and moves with the wing, so the CG-shortfall "
                                  "rule (the battery sliding forward into a longer pod) does not apply")
    found = _for_the_cg(designs)
    return PodLengthAsk() if found is None else (_lengthened(found, now_m, cap_m) or PodLengthAsk())


def longer_pod_m(search: Sequence[Optional["BalancedDesign"]], pod: PodShape,
                 no_slot: Sequence[float] = ()) -> Optional[tuple[float, str]]:
    """`pod_length_ask` as (the length, its reason); None when it asks for none."""
    ask = pod_length_ask(search, pod, no_slot)
    return None if ask.length_m is None or ask.reason is None else (ask.length_m, ask.reason)


def kept_note(now_m: float, tried_m: float, reason: str, kit_wanted: bool) -> str:
    """What the design says when the longer pod did no better: the first search's best is kept."""
    wanted = "balances and builds its kit" if kit_wanted else "balances"
    return (f"pod kept at {now_m * MM_PER_M:.0f} mm: on a pod {tried_m * MM_PER_M:.0f} mm long, tried because "
            f"{reason.split(': ', 1)[-1]}, no wing station {wanted} either; the first search's best station is kept")
