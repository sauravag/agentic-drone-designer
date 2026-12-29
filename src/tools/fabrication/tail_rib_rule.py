"""How far a flat kit's tail panel may go without a rib (SI): the film pulls at the panel's edge strips, and only a rib
holds the section's shape between them and brings the pull to the spar or to the strips' joints. So every panel has
ribs no further apart than the tail's rib pitch, and one at its tip (`tail_joint`, review B-I1 of 2026-12-29).

Stations run along the panel from the boom's axis. A tailplane's root rib lies outboard of its station and its other
ribs are centred on theirs; a fin's ribs stand up from theirs (`tail_parts.tail_rib_mid_m`)."""

from typing import Final, Sequence

from src.tools.fabrication.tubes import KitUnavailable

RIB_GAP_M: Final[float] = 0.100  # the tail's rib pitch: the most between two ribs (RIB_GAP_BASIS)
RIB_GAP_BASIS: Final[str] = (
    "chosen, 2026-12-24 (`tail_joint.SIZES_BASIS`): the tail's ribs no further apart than 100 mm; not a measured "
    "property of the film or of the edge strips, whose bending between ribs `tail_hold` checks")
PAST_M: Final[float] = 0.001  # a rod stands out this far (`tail_joint`)
EPS_M: Final[float] = 1e-9


class TailRibRefusal(KitUnavailable):
    """A tail panel with too few ribs: the ribs' stations follow the panel, so no pod cures it (as
    `wing_parts.WingRibRefusal`, rb-faults review I1)."""

    grows = None


def tip_allowance_m(rib_m: float) -> float:
    """What a panel may leave unribbed at its tip: twice a rib and PAST_M. The spar runs a rib and PAST_M past its last
    rib, so a tip rib can only follow beyond that; a spar rib closer to the tip than that is the tip rib."""
    return 2.0 * (rib_m + PAST_M)


def _faces(stations: Sequence[float], rib_m: float, is_centred: bool) -> list[tuple[float, float]]:
    """(inner, outer) face of each rib, by station."""
    return [(s, s + rib_m) if k == 0 or not is_centred else (s - 0.5 * rib_m, s + 0.5 * rib_m)
            for k, s in enumerate(stations)]


def unribbed_m(stations: Sequence[float], semi_span_m: float, rib_m: float,
               is_centred: bool) -> tuple[tuple[float, ...], float]:
    """(each stretch between two ribs, the stretch from the last rib to the tip), face to face."""
    faces = _faces(stations, rib_m, is_centred)
    return tuple(b[0] - a[1] for a, b in zip(faces, faces[1:])), semi_span_m - faces[-1][1]


def check_ribbed(name: str, stations: Sequence[float], semi_span_m: float, rib_m: float, is_centred: bool) -> None:
    """Refuses a panel with a stretch longer than RIB_GAP_M between ribs, or no rib at its tip (`tip_allowance_m`)."""
    between, tip = unribbed_m(stations, semi_span_m, rib_m, is_centred)
    worst = max(between, default=0.0)
    if worst > RIB_GAP_M + EPS_M:
        raise TailRibRefusal(f"the tail panel {name} has {worst * 1e3:.1f} mm unribbed between two ribs, more than "
                             f"the tail's chosen rib pitch of {RIB_GAP_M * 1e3:.0f} mm")
    if tip > tip_allowance_m(rib_m) + EPS_M:
        raise TailRibRefusal(f"the tail panel {name} has {tip * 1e3:.1f} mm unribbed at its tip: it has no tip rib")
