"""K-35 (kit-fix Task 6 fix round 2): spar and rod pickers take the lightest passing stock (ties: smaller diameter),
so adding a heavier stock option that passes can never make a design heavier."""

import math

import pytest

from src.schemas.fabrication import DEFAULT_FABRICATION, FabricationSettings, TubeStock
from src.tools.aero_cad.airfoil_geometry import load_airfoil
from src.tools.aero_cad.layout import TAIL_AIRFOIL_NAME
from src.tools.fabrication.tubes import (
    BOOM_DEFLECTION_FRACTION, KitUnavailable, cantilever_deflection_m, lift_boom_candidates, lift_boom_tube,
    lightest_buildable, lightest_first, pick_socket, smallest_passing,
)
from src.tools.structures.gust_basis import default_service_ceiling_m
from src.ui.examples import G1_ELECTRIC_FW
from src.tools.structures.spar_tube import (
    TailPanelInputs, epp_tail_spar, spar_station_thickness_ratio, tail_flutter_panel, tail_spar_mass_kg,
)
from tests.reference_designs import saved_kit_design

S = DEFAULT_FABRICATION
WITHOUT_NEW_RODS = S.model_copy(update={"rods_m": (0.003, 0.004, 0.005)})  # the rod stock before Task 6
PANEL_SEMI_SPAN_M = 0.573  # the G1_EPP_HAND tail panel the Task 6 review probed (27.94 N)
PANEL_ROOT_CHORD_M = 0.25
PANEL_TAPER = 0.6
G1_EPP_TAIL_LOAD_N = 27.94
# The tail flutter estimate's cruise speed: the G1 example's (`src/ui/examples.py`, 18 m/s), the class this G1_EPP
# tail panel was probed in; the altitude is the requirement default ceiling (`default_service_ceiling_m`).
FLUTTER_V_CRUISE_MS = G1_ELECTRIC_FW.cruise_speed_ms
TAIL_LOADS_N = (5.0, 15.0, G1_EPP_TAIL_LOAD_N, 40.0)
ROOT_MOMENTS_NM = (0.5, 2.0, 5.0, 10.0)
TAIL_DEPTH_M = 0.02
HEAVIER_ROD_M = 0.010


def _panel(load_n: float) -> TailPanelInputs:
    return TailPanelInputs(load_n, PANEL_SEMI_SPAN_M, PANEL_ROOT_CHORD_M, PANEL_TAPER,
                           spar_station_thickness_ratio(TAIL_AIRFOIL_NAME), surface="htail",
                           panel=tail_flutter_panel(PANEL_SEMI_SPAN_M, PANEL_ROOT_CHORD_M, PANEL_TAPER,
                                                    TAIL_AIRFOIL_NAME),
                           v_cruise_ms=FLUTTER_V_CRUISE_MS, altitude_m=default_service_ceiling_m())


def _tail_mass_kg(load_n: float, settings: FabricationSettings) -> float:
    return tail_spar_mass_kg(epp_tail_spar(_panel(load_n), settings), settings)


def test_lightest_first_ranks_by_mass_then_diameter():
    rod6, tube8, tube6 = (TubeStock(od_m=0.006, id_m=0.0), TubeStock(od_m=0.008, id_m=0.006),
                          TubeStock(od_m=0.006, id_m=0.004))
    assert lightest_first((rod6, tube8, tube6)) == [tube6, tube8, rod6]  # 15.7, 22.0, 28.3 mm^2


def test_lightest_first_breaks_a_mass_tie_by_the_smaller_diameter():
    small = TubeStock(od_m=0.005, id_m=0.0)
    large = TubeStock(od_m=0.007, id_m=math.sqrt(0.007**2 - 0.005**2))  # the same section area
    assert lightest_first((large, small)) == [small, large]


@pytest.mark.parametrize("load_n", TAIL_LOADS_N)
def test_new_rods_never_make_the_epp_tail_spar_heavier(load_n: float):
    assert _tail_mass_kg(load_n, S) <= _tail_mass_kg(load_n, WITHOUT_NEW_RODS)


def test_the_g1_epp_tail_panel_keeps_the_8x6_tube():
    """The strength pick (K-35). Task 10: where the panel is gated a stiffer tube may close its flutter requirement
    (tests/test_flutter_choice.py); the strength pick itself is unchanged."""
    root = epp_tail_spar(_panel(G1_EPP_TAIL_LOAD_N), S, require_flutter=False)[0]
    assert (root.tube.od_m, root.tube.id_m) == (0.008, 0.006)


@pytest.mark.parametrize("moment_nm", ROOT_MOMENTS_NM)
def test_a_heavier_passing_rod_never_makes_the_built_up_tail_spar_heavier(moment_nm: float):
    heavier = S.model_copy(update={"rods_m": (*S.rods_m, HEAVIER_ROD_M)})
    before = smallest_passing(((moment_nm, 0.0),), TAIL_DEPTH_M, S)
    after = smallest_passing(((moment_nm, 0.0),), TAIL_DEPTH_M, heavier)
    assert after.area_m2 <= before.area_m2


# ------------------------------------------------------------------- K-36: the lightest buildable root ---
# Each reference's built-up wing root and socket (OD, ID in m) at the default test station, recorded on the commit
# before K-36's selector (stiffened_spar_plan as build_kit plans it): the OD-first pick is already the lightest
# buildable root for these, so the selector must not move them.
REFERENCE_ROOTS: dict[str, tuple[tuple[float, float], tuple[float, float]]] = {
    # Task 6 (Task 17 re-pin): under the V_C gust g1_vtail's root steps 14x12 -> 16x14 (with bonded inserts; socket
    # 16x14 -> 18x16) and saved g1_hand's 20x16 -> 28x24 (socket 22x20 -> 32x28; its 24x20 overwrap does not fit the
    # plates, task17-logs/d/two-roots-probe.log); measured, task17-logs/full2/shard_ar.log. Master's Task 11c: the G1
    # references carry the NextVision Raptor (lighter), each root one tube down. Master merge, both together (measured,
    # merge-logs/rerun1): g1 (saved, at root x1.06) 12x10 / 14x12; g1_vtail 14x12 / 16x14; saved g1_hand 24x20 / 28x24
    "g1": ((0.012, 0.010), (0.014, 0.012)),
    "g1_vtail": ((0.014, 0.012), (0.016, 0.014)),
    "g1_hand": ((0.024, 0.020), (0.028, 0.024)),
}
NARROW_ROOT = TubeStock(od_m=0.010, id_m=0.008)
WIDE_ROOT = TubeStock(od_m=0.012, id_m=0.010)
NO_ROOT = KitUnavailable("no stock tube fits the wing at y = 0.050 m")
SOCKET_MOMENT_NM = 1.0
THICK_SLEEVE = TubeStock(od_m=0.012, id_m=0.010)  # 34.6 mm^2, listed first in OD order
THIN_SLEEVE = TubeStock(od_m=0.0121, id_m=0.0102)  # 33.3 mm^2: sleeves the 10 mm root within the 0.2 mm clearance


def test_lightest_buildable_skips_a_root_the_chain_refuses():
    def build(root: TubeStock) -> TubeStock:
        if root == NARROW_ROOT:
            raise KitUnavailable("the narrow root's socket cannot be made")
        return root
    assert lightest_buildable((NARROW_ROOT, WIDE_ROOT), build, lambda r: r.area_m2, none_fits=NO_ROOT) == WIDE_ROOT


def test_lightest_buildable_picks_the_lighter_of_two_buildable_roots():
    masses = {NARROW_ROOT: 0.3, WIDE_ROOT: 0.2}
    chosen = lightest_buildable((NARROW_ROOT, WIDE_ROOT), lambda r: r, masses.__getitem__, none_fits=NO_ROOT)
    assert chosen == WIDE_ROOT  # though it is wider


def test_lightest_buildable_breaks_a_mass_tie_by_the_smaller_diameter():
    chosen = lightest_buildable((WIDE_ROOT, NARROW_ROOT), lambda r: r, lambda _: 0.25, none_fits=NO_ROOT)
    assert chosen == NARROW_ROOT


def test_lightest_buildable_reraises_the_od_first_refusal():
    def build(root: TubeStock) -> TubeStock:
        raise KitUnavailable(f"refused {root.od_m * 1e3:.0f} mm")
    with pytest.raises(KitUnavailable, match="^refused 10 mm"):  # first; M1 names the others after it
        lightest_buildable((NARROW_ROOT, WIDE_ROOT), build, lambda r: r.area_m2, none_fits=NO_ROOT)


def test_lightest_buildable_names_every_roots_refusal():
    def build(root: TubeStock) -> TubeStock:
        raise KitUnavailable(f"refused {root.od_m * 1e3:.0f} mm")
    with pytest.raises(KitUnavailable) as caught:
        lightest_buildable((NARROW_ROOT, WIDE_ROOT), build, lambda r: r.area_m2, none_fits=NO_ROOT)
    message = str(caught.value)
    assert message.startswith("refused 10 mm")  # the OD-first refusal leads, as before K-36
    assert "10x8 mm" in message and "12x10 mm: refused 12 mm" in message


def test_lightest_buildable_keeps_the_refusal_type():
    class Narrow(KitUnavailable):
        pass

    def build(root: TubeStock) -> TubeStock:
        raise Narrow("narrow") if root == NARROW_ROOT else KitUnavailable("wide")
    with pytest.raises(Narrow):
        lightest_buildable((NARROW_ROOT, WIDE_ROOT), build, lambda r: r.area_m2, none_fits=NO_ROOT)


def test_lightest_buildable_stops_once_the_bound_cannot_beat_the_best():
    built: list[TubeStock] = []
    bounds = {NARROW_ROOT.od_m: 0.1, WIDE_ROOT.od_m: 0.5}

    def build(root: TubeStock) -> TubeStock:
        built.append(root)
        return root
    masses = {NARROW_ROOT.od_m: 0.3, WIDE_ROOT.od_m: 0.6}
    chosen = lightest_buildable((WIDE_ROOT, NARROW_ROOT), build, lambda r: masses[r.od_m], none_fits=NO_ROOT,
                                bound=lambda r: bounds[r.od_m])
    assert chosen == NARROW_ROOT and built == [NARROW_ROOT]  # 0.5 >= 0.3: the wide root is never built


def test_lightest_buildable_skips_a_root_whose_bound_refuses():
    def bound(root: TubeStock) -> float:
        if root == NARROW_ROOT:
            raise KitUnavailable("no socket")
        return root.area_m2
    chosen = lightest_buildable((NARROW_ROOT, WIDE_ROOT), lambda r: r, lambda r: r.area_m2, none_fits=NO_ROOT,
                                bound=bound)
    assert chosen == WIDE_ROOT


def test_lightest_buildable_with_no_root_raises_the_callers_refusal():
    with pytest.raises(KitUnavailable, match="no stock tube fits the wing at y = 0.050 m"):
        lightest_buildable((), lambda r: r, lambda r: r.area_m2, none_fits=NO_ROOT)


def test_pick_socket_takes_the_lightest_sleeving_tube():
    stock = S.model_copy(update={"tubes": (NARROW_ROOT, THICK_SLEEVE, THIN_SLEEVE)})
    assert pick_socket(NARROW_ROOT, SOCKET_MOMENT_NM, stock) == THIN_SLEEVE


@pytest.mark.parametrize("case", list(REFERENCE_ROOTS))
def test_the_references_keep_their_wing_root(case: str, kit_designs: dict):
    from src.tools.fabrication.build_kit import stiffened_spar_plan  # CAD stack: imported lazily (M5)
    from tests.cad_helpers import _fitted_layout

    sizing, bom = kit_designs[case]
    layout = _fitted_layout(sizing, bom)
    spar = stiffened_spar_plan(sizing, layout, load_airfoil(layout.airfoil), S)
    root = spar.segments[0].tube
    assert ((root.od_m, root.id_m), (spar.socket.od_m, spar.socket.id_m)) == REFERENCE_ROOTS[case]


# A custom stock where OD order is not mass order: a 13 x 10.8 mm root (with its 10.7 x 8 step and 15 x 13 socket)
# is narrower than the 14 x 12 mm but no lighter, and less stiff in torsion. At this cruise speed g1's reversal
# requirement (1.15 V_NE, 29.8 m/s) falls between their bare spars' reversal speeds (29.5 and 30.1 m/s, probed on
# this branch), so the narrower root needs a D-box and the wider one does not.
NARROW_HEAVY_STOCK = S.model_copy(update={"tubes": tuple(sorted(
    (*S.tubes, TubeStock(od_m=0.013, id_m=0.0108), TubeStock(od_m=0.0107, id_m=0.008),
     TubeStock(od_m=0.015, id_m=0.013)), key=lambda t: (t.od_m, t.id_m)))})
MARGINAL_CRUISE_MS = 18.5


def test_custom_stock_where_od_order_is_not_mass_order_builds_the_lighter_root():
    """Constructed-stock logic test (Task 17 group (d), coordinator ruling; was a build-chain test on saved g1 at
    MARGINAL_CRUISE_MS). Under the V_C gust no design builds a narrower-but-heavier root: saved g1 builds no root on
    NARROW_HEAVY_STOCK (the 13 mm tube needs x1.13 at y = 0.104 m), g1 at its levers' end only 16x14, and custom
    narrow-heavy tubes fail outboard or at the socket (task17-logs/d/root-choice-probe*.log,
    d/root-choice-custom-probe.log). So the ordering itself is tested on the selector: of NARROW_HEAVY_STOCK's 13 x 10.8
    mm root (first in OD order, 52.4 mm^2) and the stock 14 x 12 mm (52.0 mm^2), both buildable, the lighter wins."""
    narrow_heavy, wide_light = TubeStock(od_m=0.013, id_m=0.0108), TubeStock(od_m=0.014, id_m=0.012)
    assert narrow_heavy in NARROW_HEAVY_STOCK.tubes and wide_light in NARROW_HEAVY_STOCK.tubes
    assert narrow_heavy.area_m2 > wide_light.area_m2  # OD order is not mass order
    od_first = tuple(sorted((wide_light, narrow_heavy), key=lambda t: t.od_m))
    assert od_first[0] == narrow_heavy
    chosen = lightest_buildable(od_first, lambda root: root, lambda root: root.area_m2, none_fits=NO_ROOT)
    assert chosen == wide_light


# ------------------------------------------------------------------------ K-36: the lift boom (ruling L-3) ---
LIFT_THRUST_N = 60.0
LIFT_ARM_M = 0.4
LIFT_CAP_M = 0.040


THIN_WIDE_BOOM = TubeStock(od_m=0.025, id_m=0.023)  # 75 mm^2, I = 5440 mm^4
THICK_NARROW_BOOM = TubeStock(od_m=0.020, id_m=0.016)  # 113 mm^2, I = 4640 mm^4
TOO_FLEXIBLE_BOOM = TubeStock(od_m=0.022, id_m=0.020)  # I = 3650 mm^4: deflects past 1 % of the arm


def test_lift_boom_candidates_rank_a_lighter_wider_tube_first():
    candidates = lift_boom_candidates(LIFT_THRUST_N, LIFT_ARM_M, LIFT_CAP_M, S)
    assert candidates.index(THIN_WIDE_BOOM) < candidates.index(THICK_NARROW_BOOM)
    assert lift_boom_tube(LIFT_THRUST_N, LIFT_ARM_M, LIFT_CAP_M, S) == THIN_WIDE_BOOM


def test_lift_boom_candidates_exclude_a_tube_that_fails_r22():
    limit_m = BOOM_DEFLECTION_FRACTION * LIFT_ARM_M
    assert cantilever_deflection_m(TOO_FLEXIBLE_BOOM, LIFT_THRUST_N, LIFT_ARM_M, S) > limit_m
    assert TOO_FLEXIBLE_BOOM not in lift_boom_candidates(LIFT_THRUST_N, LIFT_ARM_M, LIFT_CAP_M, S)


def test_lift_boom_skips_a_tube_whose_clamp_cannot_be_cut(monkeypatch: pytest.MonkeyPatch, kit_designs: dict):
    from src.tools.fabrication import boom_parts  # CAD stack (M5)
    from src.tools.fabrication.build_kit import stiffened_spar_plan
    from tests.cad_helpers import _fitted_layout

    sizing, bom = kit_designs["g2"]
    real, tried = boom_parts._clamp, []

    def clamp(boom, tube, *args, **kwargs):
        tried.append(tube)
        if tube == tried[0]:
            raise KitUnavailable("BC-R1: no clamp for this tube (test)")
        return real(boom, tube, *args, **kwargs)

    monkeypatch.setattr(boom_parts, "_clamp", clamp)
    layout = _fitted_layout(sizing, bom)
    # the spar's ribs are placed for the chosen boom's own keep-out (ruling L-3), so plan it with the refusal in place
    spar = stiffened_spar_plan(sizing, layout, load_airfoil(layout.airfoil), S, strict_pin=False)
    _, tubes = boom_parts.boom_parts(layout, spar, S, lift_thrust_n=sizing.vtol_thrust_per_motor_n)
    lift = [t.tube for t in tubes if t.role == "lift_boom"]
    assert lift and tried[0] not in lift
