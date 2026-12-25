"""Task 6f2 (ruling 2026-12-18): the pod search keeps widening the pod for the centreline overwrap; the growth it
drives is measured (the pod with the overwrap's fit unchecked is the counterfactual), costed (pod mass and CD0) and
reported in the pod rows (report and results panel) and the run warnings. 6g's critic reads
`SizingOutput.overwrap_pod_growth.growth_m`. A design whose pod the overwrap does not drive is byte-identical."""

import math
from pathlib import Path
from typing import Final

import pytest

pytest.importorskip("build123d")

from src.pipeline import design_warnings  # noqa: E402
from src.schemas.assumptions import DEFAULT_ASSUMPTIONS  # noqa: E402
from src.schemas.fabrication import DEFAULT_FABRICATION  # noqa: E402
from src.schemas.knobs import ROOT_THICKNESS_SCALE_KEY  # noqa: E402
from src.schemas.state import OverwrapPodGrowth, SizingOutput  # noqa: E402
from src.tools.aero_cad import components  # noqa: E402
from src.tools.as_built import closure  # noqa: E402
from src.tools.as_built.ledger import kit_ledger  # noqa: E402
from src.tools.as_built.pod_growth import (OVERWRAP_GROWTH_LABEL, overwrap_growth_text,  # noqa: E402
                                           overwrap_pod_growth)
from src.tools.database.seed_data import seed_database  # noqa: E402
from src.tools.fabrication import kit_pod  # noqa: E402
from src.tools.fabrication.kit_gate import default_station_kit, default_station_layout  # noqa: E402
from src.tools.fabrication.kit_pod import (POD_DIAMETER_TOLERANCE_M, overwrap_free_pod, pod_fits_kit,  # noqa: E402
                                           round_pod_for)
from src.tools.fabrication.kit_pod import kit_pod as search_kit_pod  # noqa: E402
from src.tools.sizing.built_mass import BuiltMass  # noqa: E402
from src.tools.sizing.kit_structure import KIT_POD_AREAL_DENSITY_KG_M2  # noqa: E402
from src.tools.sizing.aero_model import (MISC_DRAG_FACTOR, air_properties,  # noqa: E402
                                         fuselage_drag_ratio, reynolds_number)
from src.tools.sizing.pod_shape import POD_WETTED_FACTOR, PodShape  # noqa: E402
from src.ui.electrical_presenters import pod_rows  # noqa: E402
from tests.reference_designs import CASES, LEVER_END_KNOBS, saved_kit_design  # noqa: E402
from tests.round_pods import round_pods  # noqa: E402

S = DEFAULT_FABRICATION
OVER = S.model_copy(update={"n_limit": 6.3})
# Task 17 re-pin (Task 6, V_C gust): 0.1910 -> 0.2340, saved g1_hand's root steps to 28x24 and its overwrap grows
# (task17-logs/e/pod-growth-probe.log; was task6f2-logs/probe-pod-search.log). The pod without the overwrap's fit is
# unchanged, 174.3 mm
# Master merge: the g1_hand and g1 rows run on the old saved records (g1_hand_custom, g1_custom since payload
# placement Task 11c moved saved g1 / g1_hand to the Raptor). Their pods without the overwrap's fit now start from the
# payload-inclusive kit-pod search start (payload placement, Decision 4): g1_hand 174.3 -> 203.0 mm (the built pod
# unchanged, 234.0 mm), so the overwrap's own growth is 31.0 mm, not 59.7; g1 at n 6.3 builds 182.3 mm (was 182.7)
# from the same 165.9 mm (merge-logs/undriven-probe.log)
G1_HAND_POD_M: Final[float] = 0.2340
G1_HAND_POD_WITHOUT_OVERWRAP_M: Final[float] = 0.2030  # was 0.1743, task6f2-logs/probe-pod-without-overwrap-fit.log
G1_POD_M: Final[float] = 0.1659  # saved g1's pod without the overwrap's fit (the n 6.3 rows)
# Task 17: g1_vtail at root x1.06 (172.1 mm, task17-logs/e/no-growth-probe.log). Master merge: on the Raptor the overwrap
# drives g1_vtail's pod (159.2 -> 163.2 mm) and g1's at x1.06; g1 at root x1.09 is undriven: 153.8 mm both ways
G1_UNDRIVEN_POD_M: Final[float] = 0.1538
G1_OVER_POD_M: Final[float] = 0.1823
UNDRIVEN_G1_ROOT_SCALE: Final[float] = 1.09
G1_HAND_MASS_ABS_KG: Final[float] = 0.5e-3  # the hand figures are rounded to the gram
PROBE_MM: Final[float] = 0.15e-3  # the probes printed 0.1 mm


@pytest.fixture(scope="module")
def g1_hand() -> tuple:
    _, sizing, bom = saved_kit_design("g1_hand_custom")  # master merge: the old saved g1_hand record (see above)
    return sizing, bom


def _built(sizing: SizingOutput, bom) -> BuiltMass:
    """The default-station kit's built mass as the closure books it (`closure._kit_built`), with the gear and wiring
    at 0: the saved records predate sizing's wiring estimate, and neither is a pod item."""
    anchor = closure._anchor_m(sizing, bom)
    pod = search_kit_pod(sizing, bom, S, anchor_m=anchor).pod
    layout = default_station_layout(sizing, bom, pod)
    ledger = kit_ledger(default_station_kit(sizing, bom, pod, S), 0.0, 0.0, S)
    return BuiltMass(ledger, layout.pod, anchor)


@pytest.fixture(scope="module")
def g1_hand_built(g1_hand: tuple) -> BuiltMass:
    return _built(*g1_hand)


def test_the_overwrap_drives_g1_hands_default_pod(g1_hand: tuple) -> None:
    """At the default loads the overwrap sets g1_hand's pod (234.0 mm under the V_C gust; 191.0 mm before Task 6);
    with its fit unchecked the search stops at 174.3 mm, where the strict search is refused and the unchecked one
    passes."""
    sizing, bom = g1_hand
    built = search_kit_pod(sizing, bom, S).pod.width_m
    free = overwrap_free_pod(sizing, bom, S, round_pod_for(sizing, bom, built)).width_m
    assert built == pytest.approx(G1_HAND_POD_M, abs=PROBE_MM)
    assert free == pytest.approx(G1_HAND_POD_WITHOUT_OVERWRAP_M, abs=PROBE_MM)
    assert free == search_kit_pod(sizing, bom, S, fit_overwrap=False).pod.width_m
    assert pod_fits_kit(sizing, bom, round_pod_for(sizing, bom, free), S, fit_overwrap=False)
    assert not pod_fits_kit(sizing, bom, round_pod_for(sizing, bom, free), S)


@pytest.fixture(scope="module")
def undriven(tmp_path_factory: pytest.TempPathFactory) -> tuple:
    """Task 17 group (e): under the V_C gust the overwrap drives saved g1's pod (165.9 -> 180.9 mm) and even the
    lever-end g1's (+0.8 mm), so the pod the overwrap does not drive is g1_vtail's at root x1.06 (its lever end, group
    (a)): 172.1 mm built and without the fit (task17-logs/e/no-growth-probe.log)."""
    from src.tools.database.matcher import select_bom  # noqa: PLC0415
    from src.tools.sizing.mission_solver import component_needs, size_aircraft  # noqa: PLC0415

    db = seed_database(tmp_path_factory.mktemp("undriven") / "catalog.db")
    with round_pods():  # the round pod's search (`round_pod_for`); a flat pod's wrap: test_pod_switch
        sizing = size_aircraft(CASES["g1"], {ROOT_THICKNESS_SCALE_KEY: UNDRIVEN_G1_ROOT_SCALE})
    return sizing, select_bom(db, component_needs(sizing, CASES["g1"]))


def test_a_pod_the_overwrap_does_not_drive_has_none_of_its_growth(undriven: tuple) -> None:
    sizing, bom = undriven
    built = search_kit_pod(sizing, bom, S).pod.width_m
    assert built == pytest.approx(G1_UNDRIVEN_POD_M, abs=PROBE_MM)
    assert overwrap_free_pod(sizing, bom, S, round_pod_for(sizing, bom, built)).width_m == built


def test_g1_at_n_6_3_grows_its_pod_for_the_overwrap() -> None:
    """The gust stand-in (n 6.3) on g1: the search widens 165.9 -> 182.7 mm for the overwrap (6d: 106 mm wrap,
    92 mm plates); unchecked, it stops below that."""
    # master merge: the old saved g1 record (g1_custom since payload placement Task 11c), which this family was
    # calibrated on; saved g1 carries the Raptor, whose wing the V_C gust refuses at its own root
    _, sizing, bom = saved_kit_design("g1_custom")
    built = search_kit_pod(sizing, bom, OVER).pod.width_m
    free = overwrap_free_pod(sizing, bom, OVER, round_pod_for(sizing, bom, built)).width_m
    assert built == pytest.approx(G1_OVER_POD_M, abs=PROBE_MM)
    assert free < built - POD_DIAMETER_TOLERANCE_M


def test_the_growth_is_costed_in_pod_mass_and_cd0(g1_hand: tuple, g1_hand_built) -> None:
    """Mass: the kit pod model's areal density (`kit_structure.KIT_POD_AREAL_DENSITY_KG_M2`, 1.54 kg/m2 from
    scripts/derive_kit_pod_density.py) over the wetted area the growth adds, pi POD_WETTED_FACTOR D(D L) (review
    I-1). Drag: sizing's own fuselage term (Cf(Re_L) FF(L/D) S_wet / S_ref,
    times the misc factor) at the built pod less at the pod without the overwrap, each at its own required length."""
    sizing, bom = g1_hand
    req = CASES["g1_hand"]
    growth = overwrap_pod_growth(sizing, bom, req, S, g1_hand_built)
    assert growth is not None
    built_d, free_d = g1_hand_built.pod.width_m, overwrap_free_pod(sizing, bom, S, g1_hand_built.pod).width_m
    assert (growth.pod_m, growth.pod_without_m) == (built_d, free_d)
    assert growth.growth_m == pytest.approx(built_d - free_d)
    lengths = [components.required_fuselage_length_m(sizing, bom, d) for d in (built_d, free_d)]
    added_m2 = math.pi * POD_WETTED_FACTOR * (built_d * lengths[0] - free_d * lengths[1])
    assert growth.mass_kg == pytest.approx(KIT_POD_AREAL_DENSITY_KG_M2 * added_m2)
    # by hand: 1.54 kg/m2 x pi x 0.75 x (234.0 - 203.0) mm x 1056.9 mm (the length does not move) = 119 g (Task 17:
    # 162 g on 234.0 - 174.3 mm x 747.8 mm, 45 g at the 191.0 mm pod before the V_C gust; master merge: payload
    # placement houses the old record's payload in the pod, longer, and the search starts from a pod that houses it;
    # merge-logs/undriven-probe.log, growth-lengths.log)
    assert growth.mass_kg == pytest.approx(1.54 * math.pi * 0.75 * 0.0310 * 1.0569, abs=G1_HAND_MASS_ABS_KG)
    assert growth.mass_kg == pytest.approx(0.119, abs=G1_HAND_MASS_ABS_KG)
    rho, mu = air_properties(req.service_ceiling_m, req.isa_temperature_offset_c)

    def fuselage(d: float, length: float) -> float:
        reynolds = reynolds_number(rho, req.cruise_speed_ms, length, mu)
        return fuselage_drag_ratio(PodShape.round_pod(d, length), reynolds, sizing.wing_area_m2)

    expected = MISC_DRAG_FACTOR * (fuselage(built_d, lengths[0]) - fuselage(free_d, lengths[1]))
    assert growth.cd0_delta == pytest.approx(expected)
    assert growth.mass_kg > 0.0 and growth.cd0_delta > 0.0


def test_g1_at_n_6_3_prices_its_growth_on_the_kit_pod_density() -> None:
    """By hand: 1.54 kg/m2 x pi x 0.75 x (182.3 - 165.9) mm x 1040.5 mm (the length does not move) = 62 g (Task 17:
    45 g on 182.7 - 165.9 mm x 731.4 mm, 43 g at 1.50 kg/m2; master merge: the old saved g1 record, g1_custom, has its
    payload housed in a longer pod by payload placement; merge-logs/undriven-probe.log, growth-lengths.log)."""
    _, sizing, bom = saved_kit_design("g1_custom")
    anchor = closure._anchor_m(sizing, bom)
    layout = default_station_layout(sizing, bom, search_kit_pod(sizing, bom, OVER, anchor_m=anchor).pod)
    built = BuiltMass({}, layout.pod, anchor)  # the cost reads no item
    growth = overwrap_pod_growth(sizing, bom, CASES["g1"], OVER, built)
    assert growth is not None
    assert (growth.pod_without_m, growth.pod_m) == (pytest.approx(G1_POD_M, abs=PROBE_MM),
                                                    pytest.approx(G1_OVER_POD_M, abs=PROBE_MM))
    assert growth.mass_kg == pytest.approx(1.54 * math.pi * 0.75 * 0.0164 * 1.0405, abs=G1_HAND_MASS_ABS_KG)
    assert growth.mass_kg == pytest.approx(0.0618, abs=G1_HAND_MASS_ABS_KG)  # Task 17: 0.0446 (0.043 at 1.50 kg/m2)


def test_sizings_own_pod_is_never_overwrap_growth(monkeypatch: pytest.MonkeyPatch, g1_hand: tuple,
                                                   g1_hand_built) -> None:
    """The pod without the overwrap is at least sizing's own pod: what sizing gave is not the overwrap's growth."""
    sizing, bom = g1_hand
    sized = g1_hand_built.pod.width_m - 0.005
    narrow = sizing.model_copy(update={"fuselage_diameter_m": sized})
    # below sizing's pod
    monkeypatch.setattr(kit_pod, "overwrap_free_pod", lambda *_, **__: PodShape.round_pod(0.10, 0.5))
    growth = overwrap_pod_growth(narrow, bom, CASES["g1_hand"], S, g1_hand_built)
    assert growth is not None and growth.pod_without_m == sized
    wide = sizing.model_copy(update={"fuselage_diameter_m": g1_hand_built.pod.width_m})
    assert overwrap_pod_growth(wide, bom, CASES["g1_hand"], S, g1_hand_built) is None


def test_no_growth_record_when_the_overwrap_does_not_drive_the_pod(undriven: tuple) -> None:
    sizing, bom = undriven
    assert overwrap_pod_growth(sizing, bom, CASES["g1"], S, _built(sizing, bom)) is None


GROWTH: Final[OverwrapPodGrowth] = OverwrapPodGrowth(pod_without_m=0.1743, pod_m=0.1910, mass_kg=0.021,
                                                     cd0_delta=0.0004)


def test_the_sizing_record_carries_the_growth_and_leaves_no_key_without_it(g1_hand: tuple) -> None:
    sizing, _ = g1_hand
    assert sizing.overwrap_pod_growth is None and "overwrap_pod_growth" not in sizing.model_dump_json()
    grown = sizing.model_copy(update={"overwrap_pod_growth": GROWTH})
    again = SizingOutput.model_validate_json(grown.model_dump_json())
    assert again.overwrap_pod_growth == GROWTH and again.overwrap_pod_growth.growth_m == pytest.approx(0.0167)


def test_the_growth_text_states_both_pods_and_its_cost() -> None:
    text = overwrap_growth_text(GROWTH, 0.04)
    assert text == ("174.3 → 191.0 mm (+16.7 mm) in the kit pod search at the default wing station, so the "
                    "centreline overwrap fits between the wing-box plates; cost about +21 g of pod (at the kit pod's 1.54 kg/m² "
                    "areal density, scripts/derive_kit_pod_density.py) and CD0 +0.00040 (+1.0 %)")


def test_the_pod_rows_and_the_warnings_name_the_overwrap(g1_hand: tuple) -> None:
    sizing, _ = g1_hand
    plain_rows, plain_warnings = pod_rows(sizing, None), design_warnings(sizing, None, None)
    grown = sizing.model_copy(update={"overwrap_pod_growth": GROWTH})
    text = overwrap_growth_text(GROWTH, sizing.cd0)
    assert pod_rows(grown, None) == [*plain_rows, (OVERWRAP_GROWTH_LABEL, text)]
    assert design_warnings(grown, None, None) == (*plain_warnings, f"Pod widened for the centreline overwrap: {text}.")
    assert all(OVERWRAP_GROWTH_LABEL not in row[0] for row in plain_rows)


def test_the_closure_books_the_growth_once_on_the_closed_design(monkeypatch: pytest.MonkeyPatch, g1_hand: tuple,
                                                                 g1_hand_built) -> None:
    """Measured once, on the closed design (review M-5), not on every pass; none without a kit."""
    sizing, bom = g1_hand
    calls: list[float] = []

    def measured(_sizing: object, _bom: object, _req: object, _settings: object, built: BuiltMass) -> OverwrapPodGrowth:
        calls.append(built.pod.width_m)
        return GROWTH

    monkeypatch.setattr(closure, "overwrap_pod_growth", measured)
    inputs = closure._Inputs(CASES["g1_hand"], {}, DEFAULT_ASSUMPTIONS, S, Path("unused.db"))
    closed = closure.ClosedDesign(sizing, bom, g1_hand_built, 3, ("structure", "margins"))
    assert closure._with_overwrap_growth(closed, inputs).sizing.overwrap_pod_growth == GROWTH
    assert calls == [g1_hand_built.pod.width_m]
    no_kit = closure.ClosedDesign(sizing, bom, None, 3, ("structure", "margins"))
    assert closure._with_overwrap_growth(no_kit, inputs) is no_kit and len(calls) == 1


def test_the_live_g1_hand_closes_with_its_overwrap_growth(tmp_path_factory: pytest.TempPathFactory) -> None:
    """The reference g1_hand, closed as the pipeline closes it: its pod grows for the overwrap at the default loads,
    and the closed sizing carries the growth (reporting only: its pod and mass are what they were). Task 17 group (e):
    at the default knobs the V_C gust refuses its kit (model estimate, no growth), so it is closed at its capacity
    levers' end, AR 9.073724 (`LEVER_END_KNOBS`): kit (cycle-resolved), pod 174.3 -> 215.4 mm
    (task17-logs/e/pod-growth-probe.log)."""
    db: Path = seed_database(tmp_path_factory.mktemp("db") / "catalog.db")
    closed = closure.size_as_built(CASES["g1_hand"], LEVER_END_KNOBS["g1_hand"], DEFAULT_ASSUMPTIONS, S, db)
    growth = closed.sizing.overwrap_pod_growth
    assert growth is not None and growth.pod_m == closed.sizing.built_pod_diameter_m
    assert growth.growth_m > 0.0 and math.isfinite(growth.mass_kg) and growth.cd0_delta > 0.0
