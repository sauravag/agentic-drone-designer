"""Task 6f2: the centreline overwrap's refusal carries the cause `overwrap_gap`, with the length it needs and the clear
width between the wing-box plates (ruling 2026-12-18: the pod search keeps widening for it; the cause makes it
readable)."""

import copy
import pickle
from typing import Final

import pytest

from src.schemas.fabrication import DEFAULT_FABRICATION, TubeStock
from src.tools.aero_cad.airfoil_geometry import load_airfoil
from src.tools.fabrication.fuselage_parts import wing_box_floor_m, wing_box_plate_gap_m
from src.tools.fabrication.kit_gate import default_station_layout, kit_refusal, kit_refusal_cause
from src.tools.fabrication.kit_pod import kit_pod, round_pod_for
from src.tools.fabrication.overwrap import OVERWRAP_GAP_CAUSE, OverwrapGap, size_overwrap
from src.tools.fabrication.spar_choice import kit_spar_plan
from src.tools.fabrication.tubes import WRAP_SIDES, KitUnavailable, all_refused, plate_loads
from tests.reference_designs import saved_kit_design

S = DEFAULT_FABRICATION
OVER = S.model_copy(update={"n_limit": 6.3})  # Task 6b's overload (the V_C gust's n 6.227 rounded up)
SOCKET_22: Final[TubeStock] = TubeStock(od_m=0.022, id_m=0.020)
MOMENT_NM: Final[float] = 60.0
NARROW_GAP_M: Final[float] = 0.05  # shorter than two laps of 2 x 22 mm
WIDE_GAP_M: Final[float] = 1.0
G1_FITTED_POD_M: Final[float] = 0.1659  # g1's kit pod at the default settings (task6f2-logs/probe-pod-search.log)


def test_a_short_plate_gap_refuses_with_the_overwrap_gap_cause() -> None:
    wrap = size_overwrap(MOMENT_NM, SOCKET_22, WIDE_GAP_M, S)
    with pytest.raises(OverwrapGap) as caught:
        size_overwrap(MOMENT_NM, SOCKET_22, NARROW_GAP_M, S)
    exc = caught.value
    assert isinstance(exc, KitUnavailable)  # every caller that catches a kit refusal still does
    assert exc.cause == OVERWRAP_GAP_CAUSE == "overwrap_gap"
    assert exc.needed_m == pytest.approx(WRAP_SIDES * wrap.lap_m)
    assert exc.available_m == NARROW_GAP_M
    # the text is today's, word for word (defaults byte-identical): needed and available mm
    assert str(exc) == (f"the centreline overwrap ({exc.needed_m * 1e3:.0f} mm long) does not fit between the "
                        f"wing-box plates ({NARROW_GAP_M * 1e3:.0f} mm apart)")


def test_no_refusal_when_the_overwrap_fits() -> None:
    wrap = size_overwrap(MOMENT_NM, SOCKET_22, WIDE_GAP_M, S)
    exact = size_overwrap(MOMENT_NM, SOCKET_22, WRAP_SIDES * wrap.lap_m, S)  # a gap exactly two laps wide
    assert exact == wrap


def test_an_unchecked_fit_sizes_the_same_overwrap() -> None:
    """`fit=False` (the pod search's counterfactual, `kit_pod.overwrap_free_pod`) sizes the wrap and skips the fit."""
    assert size_overwrap(MOMENT_NM, SOCKET_22, NARROW_GAP_M, S, fit=False) == size_overwrap(
        MOMENT_NM, SOCKET_22, WIDE_GAP_M, S)


def test_the_cause_survives_the_root_search_and_a_copy() -> None:
    exc = OverwrapGap("the centreline overwrap (106 mm long) does not fit between the wing-box plates (92 mm apart)",
                      needed_m=0.106, available_m=0.092)
    other = KitUnavailable("some other root's refusal")
    lead = all_refused([(SOCKET_22, exc), (TubeStock(od_m=0.020, id_m=0.018), other)])
    assert isinstance(lead, OverwrapGap) and (lead.needed_m, lead.available_m) == (0.106, 0.092)
    assert str(lead).startswith(str(exc)) and "some other root's refusal" in str(lead)
    # pickle round-trips an exception this test built itself (no untrusted data): it pins `__reduce__`
    for clone in (copy.deepcopy(exc), pickle.loads(pickle.dumps(exc))):
        assert isinstance(clone, OverwrapGap) and str(clone) == str(exc)
        assert (clone.needed_m, clone.available_m, clone.cause) == (0.106, 0.092, OVERWRAP_GAP_CAUSE)


def test_g1_at_n_6_3_on_its_default_pod_is_refused_at_the_overwrap_with_the_widths() -> None:
    """Master merge: on saved g1_custom, the old saved g1 record this file was calibrated on (saved g1 carries the
    Raptor since payload placement Task 11c, and the V_C gust refuses its wing at its own root). Task 6d's finding, now readable where it widens the pod: g1 at n 6.3 on the pod the default loads size
    (165.9 mm), its 16 mm socket's overwrap is 106 mm long and the plates stand 92 mm apart. The pod search's wing-box
    floor (`kit_pod.pod_fits_kit`) is refused with the cause and both widths."""
    _, sizing, bom = saved_kit_design("g1_custom")
    layout = default_station_layout(sizing, bom, round_pod_for(sizing, bom, G1_FITTED_POD_M))
    spar = kit_spar_plan(sizing, layout, load_airfoil(layout.airfoil), OVER, strict_pin=False)
    with pytest.raises(OverwrapGap) as caught:
        wing_box_floor_m(layout, spar, OVER, plate_loads(sizing, OVER))
    assert (round(caught.value.needed_m * 1e3), round(caught.value.available_m * 1e3)) == (106, 92)
    gap = wing_box_plate_gap_m(layout, spar, OVER, plate_loads(sizing, OVER))
    assert caught.value.available_m == pytest.approx(gap)


def test_the_kit_gate_reports_the_cause_of_its_refusal() -> None:
    """`kit_refusal_cause` reads the refusal's cause. Task 16 (the round kit retired): saved g1_custom on its fitted
    round pod is refused as a round pod (it was refused on the 12 mm insert root's socket, at n 6.3 and at the default
    loads); g1 closed on its flat pod builds there, so it has none. The overwrap's own cause rides on its refusal
    (test_a_short_plate_gap_refuses_with_the_overwrap_gap_cause, test_the_cause_survives_the_root_search_and_a_copy)."""
    from src.tools.fabrication.round_pod_kit import NO_ROUND_KIT, ROUND_POD_CAUSE  # noqa: PLC0415
    from src.tools.sizing.pod_record import built_pod  # noqa: PLC0415
    from tests.pod_fixtures import closed_design  # noqa: PLC0415

    _, sizing, bom = saved_kit_design("g1_custom")
    fitted = round_pod_for(sizing, bom, G1_FITTED_POD_M)
    assert kit_refusal_cause(sizing, bom, fitted, OVER) == ROUND_POD_CAUSE
    assert kit_refusal(sizing, bom, fitted, OVER).startswith(NO_ROUND_KIT)
    flat, flat_bom = closed_design("g1")
    assert kit_refusal_cause(flat, flat_bom, built_pod(flat), S) is None
