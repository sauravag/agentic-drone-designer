"""Task 6e: the root-section blend law, the rule-only `root_thickness_scale` knob and the sizing polar.

The blend law (spec addendum, "The blended root section", a flagged call): the base section's thickness is scaled by
s_root inboard of eta 0.10, the scale falls linearly to 1 at eta 0.40 and stays 1 outboard; camber is kept. Sizing
adds (cd_min(s_root) - cd_min(1)) x the blend's chord-weighted span fraction to the wing's profile drag; CL_max stays
the base polar's. User decision 2026-12-17: the thicker root also applies to the EPP wing's foam depth envelope (it
is what extends the foam's reach for the 18 mm sleeve), so an EPP wing sizes with a blended root.
"""

import dataclasses
import math
from pathlib import Path
from typing import Final

import numpy as np
import pytest

from src.agent.critic import STEPS, _step
from src.schemas.fabrication import DEFAULT_FABRICATION, FabricationSettings
from src.schemas.knobs import (OVERRIDE_BOUNDS, OVERRIDE_DEFAULTS, ROOT_THICKNESS_CAP, ROOT_THICKNESS_SCALE_KEY,
                               ROOT_THICKNESS_STEP)
from src.schemas.state import SizingOutput
from src.tools.aero_cad.airfoil_geometry import camber_at, load_airfoil
from src.tools.aero_cad.root_blend import (ROOT_FADE_END_ETA, ROOT_HOLD_ETA, blend_span_weight, scaled_section,
                                           section_at, thickness_scale_at)
from src.tools.fabrication.epp_kit import kit_wing_spar_inputs
from src.tools.fabrication.tubes import depth_limit_m, foam_channel_depth_m
from src.tools.sizing.aero_model import (parasite_drag_coefficient, profile_drag_cd, section_cd_min,
                                         wing_profile_drag_delta)
from src.tools.sizing.pod_shape import PodShape
from src.tools.structures.spar_tube import WingSparInputs, foam_depth_at, wing_foam_depth_at
from src.ui.examples import G1_EPP_HAND
from tests.reference_designs import G1_EPP_HAND_GUST_RATING_MS, rated
from tests.round_pods import size_on_a_round_pod

SETTINGS: Final[FabricationSettings] = DEFAULT_FABRICATION
G1_SIZING: Final[Path] = Path(__file__).parent / "data" / "kit_designs" / "g1" / "sizing.json"
RE_G1: Final[float] = 1.97e5  # the spec's probe Reynolds number
KIT_JOINT_M: Final[float] = 0.055  # Task 6c: g1_epp_hand's kit pod joint under the gust closure
SLEEVE_OD_M: Final[float] = 0.018
EPP_RATED: Final[dict[str, float]] = rated(G1_EPP_HAND_GUST_RATING_MS)  # Task 17: g1_epp_hand at 9.0 m/s
# Task 6c: the foam admits 18 mm only to y = 154.8 mm at scale 1; Task 17 re-pin: 211.8 mm on g1_epp_hand at its
# 9.0 m/s rating (the rated wing is larger and deeper; the same figure as group (c), task17-logs/c/epp6c-values.log);
# re-pinned (environment: already red in this venv at its pinning commit 8b3be18c; then battery model, pack choice,
# gust cap, balance estimate): 211.8 -> 71.5 mm, the reference wing is smaller (2.30 -> 2.21 kg), its root foam 18.2 mm
FOAM_REACH_AT_ONE_M: Final[float] = 0.0715
QUADRATURE_POINTS: Final[int] = 10_001


# ------------------------------------------------------------------------------------ blend law ---
def test_scale_holds_to_eta_0_10_then_fades_to_one_at_0_40() -> None:
    assert [thickness_scale_at(e, 1.06) for e in (0.05, 0.10, 0.25, 0.40, 0.9)] == pytest.approx(
        [1.06, 1.06, 1.03, 1.0, 1.0])
    assert (ROOT_HOLD_ETA, ROOT_FADE_END_ETA) == (0.10, 0.40)


def test_scale_one_is_exactly_one_everywhere() -> None:
    assert all(thickness_scale_at(e, 1.0) == 1.0 for e in np.linspace(0.0, 1.0, 101))


@pytest.mark.parametrize("bad", [0.99, math.nan, math.inf])
def test_a_bad_root_scale_raises(bad: float) -> None:
    with pytest.raises(ValueError):
        thickness_scale_at(0.2, bad)


@pytest.mark.parametrize("eta", [-0.01, 1.01, math.nan])
def test_an_eta_outside_the_span_raises(eta: float) -> None:
    with pytest.raises(ValueError):
        thickness_scale_at(eta, 1.06)


# ------------------------------------------------------------------------------- scaled section ---
def test_scaled_section_keeps_camber_and_scales_thickness() -> None:
    base = load_airfoil("sd7037")
    thick = scaled_section(base, 1.06)
    assert thick.thickness_ratio == pytest.approx(1.06 * base.thickness_ratio, rel=2e-3)
    assert camber_at(thick, 0.25) == pytest.approx(camber_at(base, 0.25), abs=1e-6)
    assert thick.name == "sd7037_t1.06"
    assert [x for x, _ in thick.coordinates] == [x for x, _ in base.coordinates]  # the shape's own x stations


def test_scale_one_is_the_same_shape() -> None:
    base = load_airfoil("sd7037")
    assert scaled_section(base, 1.0) is base


def test_scaled_section_is_memoised() -> None:
    base = load_airfoil("sd7037")
    assert scaled_section(base, 1.09) is scaled_section(base, 1.09)


@pytest.mark.parametrize("bad", [0.0, -1.0, math.nan, math.inf])
def test_scaled_section_refuses_a_bad_scale(bad: float) -> None:
    with pytest.raises(ValueError):
        scaled_section(load_airfoil("sd7037"), bad)


def test_section_at_follows_the_blend_law() -> None:
    base = load_airfoil("sd7037")
    semi = 1.2
    assert section_at(base, semi, 0.05, 1.06).thickness_ratio == pytest.approx(1.06 * base.thickness_ratio, rel=2e-3)
    assert section_at(base, semi, -0.05, 1.06) is section_at(base, semi, 0.05, 1.06)  # the mirrored panel
    assert section_at(base, semi, 0.25 * semi, 1.06).thickness_ratio == pytest.approx(
        1.03 * base.thickness_ratio, rel=2e-3)
    assert section_at(base, semi, 0.5 * semi, 1.06) is base
    assert section_at(base, semi, 0.05, 1.0) is base


def test_a_tip_station_a_float_past_the_semi_span_is_the_tip() -> None:
    """Task 6f2: g1_epp_hand at root x1.15 on a 145.8 mm pod put a foam station at y = semi-span x (1 + 2e-16) (the
    joint plus the panel's segments); that is the tip, not an error. A station really past the tip still raises."""
    base = load_airfoil("sd7037")
    semi = 0.9353
    tip = semi * (1.0 + 2.0 * np.finfo(float).eps)
    assert tip / semi > 1.0
    assert section_at(base, semi, tip, ROOT_THICKNESS_CAP) is base
    with pytest.raises(ValueError, match="span fraction"):
        section_at(base, semi, 1.001 * semi, ROOT_THICKNESS_CAP)


def _quadrature_weight(taper_ratio: float) -> float:
    eta = np.linspace(0.0, 1.0, QUADRATURE_POINTS)
    chord = 1.0 + (taper_ratio - 1.0) * eta
    weight = np.clip((ROOT_FADE_END_ETA - eta) / (ROOT_FADE_END_ETA - ROOT_HOLD_ETA), 0.0, 1.0)
    return float(np.trapezoid(weight * chord, eta) / np.trapezoid(chord, eta))


@pytest.mark.parametrize("taper", [0.5, 1.0])
def test_blend_weight_matches_quadrature(taper: float) -> None:
    assert blend_span_weight(taper) == pytest.approx(_quadrature_weight(taper), rel=1e-4)


def test_blend_weight_of_a_rectangular_wing_is_a_quarter() -> None:
    assert blend_span_weight(1.0) == pytest.approx(0.25, rel=1e-12)  # 0.10 held + 0.30 / 2 faded


# ------------------------------------------------------------------------------------------ knob ---
def test_knob_bounds_and_five_steps_to_the_cap() -> None:
    assert ROOT_THICKNESS_SCALE_KEY == "root_thickness_scale"
    assert OVERRIDE_BOUNDS[ROOT_THICKNESS_SCALE_KEY] == (1.0, ROOT_THICKNESS_CAP) == (1.0, 1.15)
    assert OVERRIDE_DEFAULTS[ROOT_THICKNESS_SCALE_KEY] == 1.0
    assert STEPS[ROOT_THICKNESS_SCALE_KEY] == ("add", ROOT_THICKNESS_STEP) == ("add", 0.03)
    value = 1.0
    for _ in range(5):
        value = _step(ROOT_THICKNESS_SCALE_KEY, "increase", value)
    assert value == 1.15
    assert _step(ROOT_THICKNESS_SCALE_KEY, "increase", value) == 1.15


def test_the_knob_is_not_a_user_setting() -> None:
    from src.schemas.changes import KnobChanges

    assert ROOT_THICKNESS_SCALE_KEY not in KnobChanges.model_fields  # rule-only (user decision 2026-12-17)


# --------------------------------------------------------------------------------------- polar ---
def test_section_cd_min_at_one_is_the_base_profile_drag() -> None:
    assert section_cd_min("sd7037", RE_G1, None) == profile_drag_cd("sd7037", RE_G1, None)
    assert section_cd_min("sd7037", RE_G1, 0.3) == profile_drag_cd("sd7037", RE_G1, 0.3)


def test_wing_drag_delta_is_zero_at_one_and_small_and_positive_above() -> None:
    d = wing_profile_drag_delta("sd7037", RE_G1, None, 1.06, 0.5)
    assert wing_profile_drag_delta("sd7037", RE_G1, None, 1.0, 0.5) == 0.0
    assert 0.0 < d < 0.1 * section_cd_min("sd7037", RE_G1, None)


def test_the_thicker_section_drags_more_as_the_spec_probe_found() -> None:
    # spec addendum, lever 2: NeuralFoil cd_min at Re 1.97e5 is 0.00911 at x1.0, 0.00921 at x1.04, 0.00949 at x1.137
    cds = [section_cd_min("sd7037", RE_G1, None, s) for s in (1.0, 1.04, 1.137)]
    assert cds[0] < cds[1] < cds[2]
    assert cds[2] - cds[0] == pytest.approx(0.00949 - 0.00911, rel=0.25)


def test_parasite_drag_adds_the_wing_delta_inside_the_misc_factor() -> None:
    args = (1.0, 0.2, 0.009, PodShape.round_pod(0.12, 1.2), 2e6, (), 0, 0.0)
    plain = parasite_drag_coefficient(*args)
    assert parasite_drag_coefficient(*args, wing_profile_delta=0.0) == plain
    assert parasite_drag_coefficient(*args, wing_profile_delta=1e-4) == pytest.approx(plain + 1.15e-4, rel=1e-9)


# ------------------------------------------------------------------------------------- records ---
def test_old_sizing_records_default_to_scale_one() -> None:
    data = SizingOutput.model_validate_json(G1_SIZING.read_text()).model_dump(mode="json")
    data.pop("root_thickness_scale", None)
    assert SizingOutput.model_validate(data).root_thickness_scale == 1.0


def test_a_sizing_record_refuses_a_scale_below_one() -> None:
    data = SizingOutput.model_validate_json(G1_SIZING.read_text()).model_dump(mode="json")
    with pytest.raises(ValueError):
        SizingOutput.model_validate({**data, "root_thickness_scale": 0.97})


# -------------------------------------------------------------------------------------- sizing ---
@pytest.fixture(scope="module")
def epp_sized() -> SizingOutput:
    # Task 17 group (e): g1_epp_hand at its gust rating (Task 6 decision A), as every other g1_epp_hand fixture; at the
    # full gust the blended root also moves its spar choice and MTOW, so the root-drag row would not isolate the drag
    # (task17-logs/e/root-drag-probe.log). On the round pod, as pinned (`size_on_a_round_pod`)
    return size_on_a_round_pod(G1_EPP_HAND, EPP_RATED)


@pytest.fixture(scope="module")
def epp_blended() -> SizingOutput:
    return size_on_a_round_pod(G1_EPP_HAND, {**EPP_RATED, ROOT_THICKNESS_SCALE_KEY: 1.06})


def test_default_sizing_records_scale_one(epp_sized: SizingOutput) -> None:
    assert epp_sized.root_thickness_scale == 1.0


def test_an_epp_wing_sizes_with_a_blended_root(epp_sized: SizingOutput, epp_blended: SizingOutput) -> None:
    assert epp_blended.root_thickness_scale == 1.06
    assert epp_blended.cl_max == epp_sized.cl_max  # CL_max stays the base polar's
    assert epp_blended.cd0 > epp_sized.cd0  # the thicker root's profile drag


# ------------------------------------------------------------------------------ EPP depth envelope ---
@pytest.fixture(scope="module")
def epp_wing(epp_sized: SizingOutput) -> WingSparInputs:
    return dataclasses.replace(kit_wing_spar_inputs(epp_sized, SETTINGS), joint_y_m=KIT_JOINT_M)


def test_the_epp_depth_envelope_is_unchanged_at_one(epp_wing: WingSparInputs) -> None:
    assert epp_wing.root_thickness_scale == 1.0
    plain = foam_depth_at(epp_wing.spar_thickness_ratio, epp_wing.chord_at, SETTINGS)
    blended = wing_foam_depth_at(epp_wing, SETTINGS)
    assert all(blended(y) == plain(y) for y in np.linspace(0.0, epp_wing.semi_span_m, 41))


def test_the_epp_depth_envelope_follows_the_blend_law(epp_wing: WingSparInputs) -> None:
    wing = dataclasses.replace(epp_wing, root_thickness_scale=1.06)
    depth = wing_foam_depth_at(wing, SETTINGS)
    semi = wing.semi_span_m
    root_thickness = 1.06 * wing.spar_thickness_ratio * wing.chord_at(KIT_JOINT_M)
    assert depth(KIT_JOINT_M) == pytest.approx(foam_channel_depth_m(root_thickness, SETTINGS), rel=1e-12)
    plain = foam_depth_at(wing.spar_thickness_ratio, wing.chord_at, SETTINGS)
    assert depth(0.5 * semi) == plain(0.5 * semi)  # outboard of eta 0.40: unchanged


def test_a_thicker_epp_root_extends_the_foam_reach_of_the_18mm_sleeve(epp_wing: WingSparInputs) -> None:
    def reach(scale: float) -> float:
        wing = dataclasses.replace(epp_wing, root_thickness_scale=scale)
        return depth_limit_m(wing_foam_depth_at(wing, SETTINGS), SLEEVE_OD_M, KIT_JOINT_M, wing.semi_span_m)

    assert reach(1.0) == pytest.approx(FOAM_REACH_AT_ONE_M, abs=1e-4)
    assert reach(1.0) < reach(1.06) < reach(ROOT_THICKNESS_CAP)


def test_the_epp_sizing_selects_its_spar_on_the_blended_envelope(epp_blended: SizingOutput) -> None:
    assert kit_wing_spar_inputs(epp_blended, SETTINGS).root_thickness_scale == 1.06


def test_the_llm_cannot_move_the_root_thickness() -> None:
    # rule-only (user decision 2026-12-17): `Knob` names it so the rule's Adjustment validates, but an LLM proposal
    # on it is refused from the commit that adds it (Task 6g adds the rule that moves it)
    from src.agent.agent_schemas import Adjustment
    from src.agent.critic import _refused

    proposal = Adjustment(knob=ROOT_THICKNESS_SCALE_KEY, direction="increase", reason="thicker root")
    assert _refused(proposal, [])
    assert not _refused(Adjustment(knob="aspect_ratio", direction="increase", reason="L/D"), [])


# ------------------------------------------------------------------------------ fix round 1 (6e review) ---
def test_sizing_selects_the_epp_spar_on_the_blended_envelope_and_the_kit_selects_the_same(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """Sizing's own path (mass_model -> epp_wing_spar_mass_kg) sees the scale, and the kit's inputs built from the
    sized output select the same spar with the same mass."""
    from src.tools.sizing import mass_model
    from src.tools.structures.spar_tube import epp_wing_spar

    seen: list[tuple[WingSparInputs, float]] = []
    real = mass_model.epp_wing_spar_mass_kg

    def spy(wing: WingSparInputs, *args: object, **kwargs: object) -> float:
        seen.append((wing, real(wing, *args, **kwargs)))
        return seen[-1][1]

    monkeypatch.setattr(mass_model, "epp_wing_spar_mass_kg", spy)
    sized = size_on_a_round_pod(G1_EPP_HAND, {ROOT_THICKNESS_SCALE_KEY: 1.06})
    assert seen and all(wing.root_thickness_scale == 1.06 for wing, _ in seen)
    # rewritten (battery model): the pack loop closes several buses to their own masses and keeps the lightest, so
    # sizing's last evaluation need not be the kept design's; its evaluation is the one at the sized MTOW
    last_wing, last_kg = min(seen, key=lambda pair: abs(pair[0].mtow_kg - sized.mtow_kg))
    kit_wing = kit_wing_spar_inputs(sized, SETTINGS)
    assert kit_wing.root_thickness_scale == 1.06
    kit_spar = epp_wing_spar(kit_wing, SETTINGS)
    # sizing's last evaluation and its output differ in MTOW by ~1e-12 relative, so compare the stock layout
    assert _stock(kit_spar.plan) == _stock(epp_wing_spar(last_wing, SETTINGS).plan)
    assert kit_spar.mass_kg(SETTINGS) == pytest.approx(last_kg, rel=1e-6)


def _stock(plan: object) -> tuple[object, ...]:
    return (*((s.tube, tuple(i.tube for i in s.inserts), s.sleeved) for s in plan.segments), plan.socket)


def test_the_root_drag_enters_cd0_times_the_finish_and_misc_factors(monkeypatch: pytest.MonkeyPatch,
                                                                    epp_sized: SizingOutput) -> None:
    from src.tools.sizing import mission_solver
    from src.tools.sizing.aero_model import EPP_SURFACE_DRAG_FACTOR, MISC_DRAG_FACTOR

    raw: list[float] = []
    real = mission_solver.wing_profile_drag_delta

    def spy(*args: object) -> float:
        raw.append(real(*args))
        return raw[-1]

    monkeypatch.setattr(mission_solver, "wing_profile_drag_delta", spy)
    # Task 6f books the blended root's foam, which moves MTOW (and so the geometry): hold the foam at the base
    # section here, so the drag is the only change and the cd0 difference is the drag term alone
    from src.tools.sizing import mass_model
    from src.tools.sizing.epp_mass import epp_surface_mass_kg

    def base_foam(area_m2: float, mean_chord_m: float, thickness_ratio: float, density_kg_m3: float,
                  root_thickness_scale: float = 1.0) -> float:
        return epp_surface_mass_kg(area_m2, mean_chord_m, thickness_ratio, density_kg_m3)

    monkeypatch.setattr(mass_model, "epp_wing_foam_mass_kg", base_foam)
    blended = size_on_a_round_pod(G1_EPP_HAND, {**EPP_RATED, ROOT_THICKNESS_SCALE_KEY: 1.06})
    # the same geometry (MTOW equal to ~1e-12 relative: the pack and every part are unchanged)
    assert blended.wing_area_m2 == pytest.approx(epp_sized.wing_area_m2, rel=1e-9)
    assert raw and all(delta > 0.0 for delta in raw)
    # rewritten (pack choice, ea622e39 / 70024f9b): the pack loop evaluates several buses and keeps the lightest, so
    # the kept design's drag term is one of the evaluations, not always the last
    difference = blended.cd0 - epp_sized.cd0
    assert any(difference == pytest.approx(MISC_DRAG_FACTOR * EPP_SURFACE_DRAG_FACTOR * delta, rel=1e-6)
               for delta in raw), (difference, raw)


def test_the_epp_foam_reach_of_the_18mm_sleeve_at_the_reference_scales(epp_wing: WingSparInputs) -> None:
    """Pinned (spec addendum, decision 2026-12-17, the lever order): g1_epp_hand at the 55 mm kit joint."""
    def reach(scale: float) -> float:
        wing = dataclasses.replace(epp_wing, root_thickness_scale=scale)
        return depth_limit_m(wing_foam_depth_at(wing, SETTINGS), SLEEVE_OD_M, KIT_JOINT_M, wing.semi_span_m)

    # Task 17 re-pin, g1_epp_hand at its 9.0 m/s rating (task17-logs/e/root-blend-1.log): was [154.8, 237.3, 300.2];
    # re-pinned (environment: already red in this venv at its pinning commit 8b3be18c; then battery model, pack
    # choice, gust cap, balance estimate): [211.8, 281.4, 335.1] -> [71.5, 173.7, 249.8] (the smaller reference wing)
    assert [round(reach(s) * 1e3, 1) for s in (1.0, 1.06, ROOT_THICKNESS_CAP)] == [71.5, 173.7, 249.8]


def test_one_root_scale_check_serves_the_blend_and_the_polar() -> None:
    from src.tools.aero_cad.root_blend import check_root_scale

    with pytest.raises(ValueError) as by_blend:
        check_root_scale(0.99)
    with pytest.raises(ValueError) as by_polar:
        wing_profile_drag_delta("sd7037", RE_G1, None, 0.99, 0.5)
    assert str(by_polar.value) == str(by_blend.value)
    check_root_scale(1.0)  # no raise


def test_the_kit_epp_foam_carries_the_root_scale(epp_blended: SizingOutput) -> None:
    from src.tools.fabrication.epp_kit import kit_epp_foam

    assert kit_epp_foam(epp_blended).root_thickness_scale == 1.06
