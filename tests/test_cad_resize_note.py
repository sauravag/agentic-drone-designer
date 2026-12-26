"""The run's notes say, item by item, why the design re-sized on the CAD ledger differs from the closure's when it does
by more than CAD_RERUN_TOL (pod and boom plan Task 13b, item 2: g1's 74 g is mostly the pack re-pick and the routed
wiring, not the wing station)."""

from pathlib import Path

import pytest

from src.schemas.assumptions import DEFAULT_ASSUMPTIONS as A
from src.tools.as_built.closed_design import CAD_RERUN_TOL, ClosedDesign, _cad_result
from src.tools.database.matcher import select_bom
from src.tools.database.seed_data import seed_database
from src.tools.sizing.built_mass import BuiltMass
from src.tools.sizing.mission_solver import component_needs, size_aircraft
from src.tools.sizing.pod_record import sized_pod
from tests.reference_designs import CASES


@pytest.fixture(scope="module")
def host(tmp_path_factory: pytest.TempPathFactory) -> ClosedDesign:
    db: Path = seed_database(tmp_path_factory.mktemp("note") / "c.db")
    sizing = size_aircraft(CASES["g1"])
    pod = sized_pod(sizing)
    return ClosedDesign(sizing, select_bom(db, component_needs(sizing, CASES["g1"]), A),
                        BuiltMass({"wiring": sizing.estimated_wiring_kg}, pod, pod.width_m), 5, ("structure", "m"))


def _resized(host: ClosedDesign, d_mtow: float, d_battery: float, d_wiring: float, d_fuselage: float):
    s = host.sizing
    breakdown = {**s.empty_mass_breakdown, "wiring": s.empty_mass_breakdown["wiring"] + d_wiring,
                 "fuselage": s.empty_mass_breakdown["fuselage"] + d_fuselage}
    return s.model_copy(update={"mtow_kg": s.mtow_kg + d_mtow, "battery_mass_kg": s.battery_mass_kg + d_battery,
                                "battery_pack_name": "Li-ion 18650 high-drain 2.5Ah 4S7P",
                                "empty_mass_breakdown": breakdown})


def test_a_re_size_that_moved_says_what_moved_it_item_by_item(host: ClosedDesign) -> None:
    # Arrange: g1's 74 g, as measured in OpenVSP (Task 13b)
    resized = _resized(host, 0.074, 0.052, 0.036, -0.025)
    # Act
    closed = _cad_result(host, resized, host.bom, host.built)  # type: ignore[arg-type]
    # Assert
    line = closed.notes[-1]
    assert line.startswith("CAD re-size against the closure, by item: "), line
    assert f"battery +52 g ({host.sizing.battery_pack_name} -> Li-ion 18650 high-drain 2.5Ah 4S7P)" in line
    assert "wiring +36 g" in line and "fuselage -25 g" in line


def test_a_re_size_within_the_tolerance_adds_no_such_line(host: ClosedDesign) -> None:
    small = 0.5 * CAD_RERUN_TOL * host.sizing.mtow_kg
    closed = _cad_result(host, _resized(host, small, 0.0, small, 0.0), host.bom, host.built)  # type: ignore[arg-type]
    assert not any(note.startswith("CAD re-size against the closure") for note in closed.notes)
