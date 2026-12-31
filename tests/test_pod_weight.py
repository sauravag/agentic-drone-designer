"""What a pod's drag costs in stored energy (`mission_profile.drag_area_kg_per_m2`) and the pod that makes the aircraft
lightest (`pod_contents.best_pod`), against sizing's own mission integration run with each pod's drag. The estimates are
before resizing: the take-off weight, wing, tail and speeds stay as sized."""

import dataclasses
import math
from typing import Final, Iterator

import pytest

pytest.importorskip("build123d")

from src.schemas.components import SelectedBOM  # noqa: E402
from src.schemas.state import SizingOutput  # noqa: E402
from src.tools.aero_cad import components  # noqa: E402
from src.tools.database.matcher import select_bom  # noqa: E402
from src.tools.database.packs import planning_specific_energy_wh_kg  # noqa: E402
from src.tools.sizing import mission_solver as solver  # noqa: E402
from src.tools.sizing.aero_model import air_properties, corner_drag_factor  # noqa: E402
from src.tools.sizing.mass_model import FUEL_SYSTEM_FRACTION, pod_shell_areal_kg_m2, pod_shell_kg  # noqa: E402
from src.tools.sizing.mission_profile import (drag_area_kg_per_m2, electric_storage,  # noqa: E402
                                              hybrid_storage, simulate)
from src.tools.sizing.pod_contents import best_pod, pod_for  # noqa: E402
from src.tools.sizing.pod_shape import PodShape  # noqa: E402
from src.tools.fabrication.build_kit import kit_eligible  # noqa: E402
from tests.reference_designs import CASES, DESIGN_KNOBS  # noqa: E402
from tests.test_pod_contents_fit import _options  # noqa: E402

MISC: Final[float] = 1.15  # sizing's factor on the whole parasite drag
Sized = tuple[solver._Evaluation, SizingOutput, SelectedBOM]


@pytest.fixture(scope="module")
def sized(catalog) -> Iterator[dict[str, Sized]]:
    """Each reference with the evaluation its record was written from."""
    out: dict[str, Sized] = {}
    with pytest.MonkeyPatch.context() as patch:
        seen: list[solver._Evaluation] = []
        real = solver._to_output
        patch.setattr(solver, "_to_output", lambda ev: (seen.append(ev), real(ev))[1])
        for case, req in CASES.items():
            sizing = solver.size_aircraft(req, DESIGN_KNOBS.get(case))
            evaluation = next(ev for ev in reversed(seen) if ev.mtow_out == sizing.mtow_kg)
            out[case] = evaluation, sizing, select_bom(catalog, solver.component_needs(sizing, req))
    yield out


def _rate(ev: solver._Evaluation, sizing: SizingOutput) -> float:
    d = ev.design
    return drag_area_kg_per_m2(d.req, d.airframe, d.propulsion, sizing.energy_reserve_fraction, d.assumptions,
                               d.hardware.cell_chemistry, ev.plan, d.efficiencies)


def _store_kg(ev: solver._Evaluation, sizing: SizingOutput, extra_cda_m2: float, steady: bool = False) -> float:
    """What the mission stores with `extra_cda_m2` more drag area: the battery's energy mass, or a hybrid's fuel with
    its fuel system. `steady` flies a hybrid at a constant weight with a generator that covers every watt."""
    d, aero = ev.design, ev.aero
    burn_scale, generator_w = (1e-6, math.inf) if steady else (1.0, ev.generator_power_w)
    aero = dataclasses.replace(aero, cd0=aero.cd0 + extra_cda_m2 / aero.geom.wing_area_m2)
    hotel = solver.hotel_power_w(d.req, d.avionics.energy_power_w)
    trace = simulate(ev.plan, ev.mtow_out, aero, hotel, generator_w,
                     burn_scale * d.assumptions.bsfc_kg_per_kwh / 3.6e6, d.efficiencies)
    reserve = sizing.energy_reserve_fraction
    if d.propulsion == "series_hybrid":
        return hybrid_storage(trace, ev.generator_power_w, reserve, d.assumptions).fuel_mass_kg * (
            1 + FUEL_SYSTEM_FRACTION) / burn_scale
    chemistry = d.hardware.cell_chemistry
    energy_j = electric_storage(trace, reserve, d.assumptions, chemistry).battery_energy_j
    # Task 17b (battery model): the pack's planning specific energy is the packs model's, no longer an assumption's
    return energy_j / 3600.0 / planning_specific_energy_wh_kg(chemistry, d.assumptions)


@pytest.mark.parametrize("case", sorted(CASES))
def test_drags_cost_is_what_the_mission_would_store_for_it(sized: dict[str, Sized], case: str) -> None:
    """One more square centimetre of the pod's drag area, through sizing's own time steps."""
    ev, sizing, _ = sized[case]
    step = 1e-4
    stored = (_store_kg(ev, sizing, MISC * step, True) - _store_kg(ev, sizing, 0.0, True)) / step
    assert _rate(ev, sizing) == pytest.approx(stored, rel=1e-5)


def test_a_hybrids_drag_costs_a_little_less_than_the_rate(sized: dict[str, Sized]) -> None:
    """What the docstring leaves out, measured: the extra fuel burned also lightens the aircraft, and
    in the climb the buffer pack covers what the generator cannot (together about 11 % on g3)."""
    ev, sizing, _ = sized["g3"]
    stored = (_store_kg(ev, sizing, MISC * 1e-4) - _store_kg(ev, sizing, 0.0)) / 1e-4
    assert 0.85 < stored / _rate(ev, sizing) < 0.92


def test_a_longer_mission_makes_drag_cost_more(sized: dict[str, Sized]) -> None:
    """By hand for the loiter: dynamic pressure x speed x time over the efficiency and the usable energy."""
    ev, sizing, _ = sized["g1"]
    d = ev.design
    extra_s = 7200.0
    longer = d.req.model_copy(update={"endurance_hours": d.req.endurance_hours + extra_s / 3600.0})
    plan = tuple(dataclasses.replace(p, duration_s=p.duration_s + extra_s) if p.name == "Loiter" else p
                 for p in ev.plan)
    rate = drag_area_kg_per_m2(longer, d.airframe, d.propulsion, 0.2, d.assumptions, "li_ion", plan, d.efficiencies)
    base = drag_area_kg_per_m2(d.req, d.airframe, d.propulsion, 0.2, d.assumptions, "li_ion", ev.plan, d.efficiencies)
    loiter = next(p for p in ev.plan if p.name == "Loiter")
    watts = 0.5 * loiter.rho * loiter.speed_ms**3 / d.efficiencies.forward_for("Loiter")
    # Task 17b re-pin (battery model): the li-ion planning specific energy is the packs model's best delivered large-pack
    # figure, 222.84 Wh/kg on the offered cells (was the assumption's 200 Wh/kg)
    wh_kg = planning_specific_energy_wh_kg("li_ion", d.assumptions)
    assert wh_kg == pytest.approx(222.84, abs=0.01)
    assert rate - base == pytest.approx(MISC * watts * extra_s / (0.8 * wh_kg * 3600.0), rel=1e-9)


def _cda_m2(pod: PodShape, reynolds_per_m: float) -> float:
    """The pod's drag area by hand: turbulent friction at the pod's length, Raymer's body form factor, the corners."""
    fineness = pod.length_m / pod.equivalent_diameter_m
    friction = 0.455 / math.log10(reynolds_per_m * pod.length_m) ** 2.58
    return friction * (1 + 60 / fineness**3 + fineness / 400) * corner_drag_factor(pod) * pod.wetted_area_m2


@pytest.mark.parametrize("case", sorted(CASES))
def test_the_pick_is_the_lightest_within_the_cap_for_each_reference(sized: dict[str, Sized], case: str) -> None:
    """Every arrangement flown through the mission with its own drag, plus its shell: of the pods no wider than
    the default pack's narrower one, none is lighter than the pick."""
    ev, sizing, bom = sized[case]
    req, is_kit = ev.design.req, kit_eligible(sizing)
    rho, mu = air_properties(req.service_ceiling_m, req.isa_temperature_offset_c)
    reynolds_per_m = rho * req.cruise_speed_ms / mu
    options, default = ([o.contents for o in group] for group in _options((sizing, bom)))
    index, _ = best_pod(options, default, is_kit, 1.0, 0.0, reynolds_per_m,
                        pod_shell_areal_kg_m2(sizing.mtow_kg, is_kit), _rate(ev, sizing))
    areal = 1.54 if is_kit else 1.0 + 0.002 * sizing.mtow_kg
    pods = [pod_for(o, is_kit) for o in options]
    flown = _cda_m2(ev.aero.geom.pod, reynolds_per_m)
    weights = [areal * p.wetted_area_m2 + _store_kg(ev, sizing, MISC * (_cda_m2(p, reynolds_per_m) - flown))
               for p in pods]
    cap = min(pod_for(o, is_kit).width_m for o in default)  # the default pack with the bay in one lane and in two
    allowed = [w for w, p in zip(weights, pods) if p.width_m <= cap + 1e-9]
    assert pods[index].width_m <= cap + 1e-9
    assert weights[index] == pytest.approx(min(allowed), abs=1e-6)
    assert len(options) == 1 or weights[index] < max(weights) - 1e-3


def test_a_long_and_a_short_mission_pick_different_pods(sized: dict[str, Sized]) -> None:
    ev, sizing, bom = sized["g1"]
    d = ev.design
    options, default = ([o.contents for o in group] for group in _options((sizing, bom)))

    def pick(hours: float) -> PodShape:
        req = d.req.model_copy(update={"endurance_hours": hours})
        plan = tuple(dataclasses.replace(p, duration_s=req.endurance_s) if p.name == "Loiter" else p for p in ev.plan)
        rate = drag_area_kg_per_m2(req, d.airframe, d.propulsion, 0.2, d.assumptions, "li_ion", plan, d.efficiencies)
        return best_pod(options, default, True, 1.0, 0.0, 1.0e6, 1.54, rate)[1]
    short, long = pick(0.25), pick(12.0)
    # Task 17b re-pin (battery model): on g1's Samsung 50E pack the long mission's pod is longer and slimmer in section
    # (102.1 x 76.3 mm against 101.0 x 94.5 mm), though 1.1 mm wider: it was narrower on the old pack
    assert long.length_m > short.length_m and long.equivalent_diameter_m < short.equivalent_diameter_m


def test_the_shell_rate_is_the_models_own() -> None:
    pod = PodShape.flat(0.12, 0.10, 0.70)
    for is_kit in (True, False):
        assert pod_shell_kg(4.0, pod, is_kit) == pod_shell_areal_kg_m2(4.0, is_kit) * pod.wetted_area_m2


def test_a_hovering_phase_costs_nothing_for_drag(sized: dict[str, Sized]) -> None:
    ev, sizing, _ = sized["g2"]
    d = ev.design
    assert any(p.is_hover for p in ev.plan)
    forward = tuple(p for p in ev.plan if not p.is_hover)
    assert drag_area_kg_per_m2(d.req, d.airframe, d.propulsion, sizing.energy_reserve_fraction, d.assumptions,
                               d.hardware.cell_chemistry, forward, d.efficiencies) == _rate(ev, sizing)
