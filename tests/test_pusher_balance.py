"""Boom-end pusher balance search with a floored pod (whole-branch review I1, phase 2): a wing station whose tail
plus propeller gap ends ahead of the boom root is infeasible, like a station with no packing slot, not fatal. On the
hand-launched V-tail pusher since Task 13g (the wheeled G1 V-tail is retired)."""

from pathlib import Path

import pytest

pytest.importorskip("build123d")

from src.schemas.components import SelectedBOM  # noqa: E402
from src.schemas.state import SizingOutput  # noqa: E402
from src.tools.aero_cad import build  # noqa: E402
from src.tools.aero_cad.cad_packer import CADPackingError  # noqa: E402
from src.tools.aero_cad.layout import AircraftLayout, layout_from_sizing  # noqa: E402
from src.tools.sizing.layouts import PusherBoomClearanceError  # noqa: E402
from src.tools.sizing.pod_shape import PodShape  # noqa: E402
from tests.cad_helpers import _synthetic_aero, _synthetic_oml  # noqa: E402

# Task 13g, on g1_epp_hand (probe 2026-12-26; g1_vtail's were 1.5 and 4.0): floored 70 % over its sized length, the
# stations up to 0.30 cannot hold the boom; floored x5, no scan station puts the tail and propeller gap behind its root
FLOORED_POD_FACTOR: float = 1.7
UNBUILDABLE_POD_FACTOR: float = 5.0
INFEASIBLE_STATION: float = 0.30


@pytest.fixture(scope="module")
def vtail_round(round_designs: dict) -> tuple[SizingOutput, SelectedBOM]:
    """g1_epp_hand on the round pod (`round_pods`), where the factors below were probed: since 2026-12-31 the app sizes
    it flat (Task 1 of the hand-launched flat pod plan), and a flat pod floors its length through the kit pod search
    instead; the balance search's handling of an infeasible station is the same code on either."""
    return round_designs["g1_epp_hand"]


def _synthetic_analyser(tmp_path: Path):
    def analyse(layout: AircraftLayout) -> build.OmlAnalysis:
        step = _synthetic_oml(layout, tmp_path / f"oml_{layout.wing_station:.4f}.step")
        return build.OmlAnalysis(_synthetic_aero(layout), tmp_path / "oml.vsp3", step)
    return analyse


def _floor_pod(monkeypatch: pytest.MonkeyPatch, sizing: SizingOutput, factor: float) -> None:
    monkeypatch.setattr(build, "required_fuselage_length_m", lambda *_: factor * sizing.fuselage_length_m)


def test_boom_ending_ahead_of_its_root_is_a_clearance_error(vtail_round: tuple[SizingOutput, SelectedBOM]) -> None:
    sizing, bom = vtail_round
    with pytest.raises(PusherBoomClearanceError, match="ahead of its root"):
        layout_from_sizing(sizing, INFEASIBLE_STATION,
                           PodShape.round_pod(sizing.fuselage_diameter_m,
                                              FLOORED_POD_FACTOR * sizing.fuselage_length_m),
                           propeller_diameter_m=bom.cruise_propeller.diameter_m)


def test_infeasible_forward_station_does_not_abort_the_search(vtail_round: tuple[SizingOutput, SelectedBOM],
                                                              tmp_path: Path,
                                                              monkeypatch: pytest.MonkeyPatch) -> None:
    sizing, bom = vtail_round
    _floor_pod(monkeypatch, sizing, FLOORED_POD_FACTOR)
    design = build.balance_design(sizing, bom, _synthetic_analyser(tmp_path))
    assert design.layout.wing_station > INFEASIBLE_STATION
    assert design.packing.is_balanced and design.packing.interference_count == 0


def test_no_feasible_station_is_a_readable_packing_error(vtail_round: tuple[SizingOutput, SelectedBOM], tmp_path: Path,
                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    sizing, bom = vtail_round
    _floor_pod(monkeypatch, sizing, UNBUILDABLE_POD_FACTOR)
    with pytest.raises(CADPackingError, match="no wing station produced a packable layout.*boom"):
        build.balance_design(sizing, bom, _synthetic_analyser(tmp_path))
