"""The hand-launched flat pod, Task 1 (the owner's decisions of 2026-12-31): a hand-launched pusher with its propeller at
the tail boom's end and an EPP wing sizes onto a flat pod with a pointed nose; every other hand-launched design keeps
its round pod and its reason. A blunt nose, its leg and its steering servo belong to wheels, never to a flat pod as
such."""

from functools import lru_cache
from pathlib import Path
from typing import Final, Optional

import pytest

from src.schemas.assumptions import DEFAULT_ASSUMPTIONS as A
from src.schemas.fabrication import DEFAULT_FABRICATION as S
from src.schemas.requirements import OperationalRequirements
from src.schemas.state import SizingOutput
from src.tools.aero_cad.layout import AircraftLayout, layout_from_sizing
from src.tools.aero_cad.nose_gear import SERVO_NAME
from src.tools.database.seed_data import seed_database
from src.tools.electrical.wiring import output_numbers
from src.tools.fabrication.control_servos import controller_servos
from src.tools.fabrication.round_pod_kit import NO_ROUND_KIT
from src.tools.sizing.mission_solver import size_aircraft
from src.tools.sizing.pod_pass import (ROUND_FOR_BELLY, ROUND_FOR_BOOMS, ROUND_FOR_INSIDE, round_pod_reason,
                                      round_pod_reason_for)
from src.tools.sizing.pod_record import sized_pod
from tests.reference_designs import BUILT_UP_PUSHER, G1_ELECTRIC_FW, G1_EPP_HAND, G1_HAND_LAUNCH

PUSHER: Final[str] = "single_boom_vtail_pusher"
TRACTOR: Final[str] = "pod_boom_tractor"


@lru_cache(maxsize=None)
def _sized(req: OperationalRequirements) -> SizingOutput:
    return size_aircraft(req)


# ------------------------------------------------------------------------------------------- the rule ---
@pytest.mark.parametrize(("launch", "layout", "wing", "inside", "reason"), [
    ("hand", PUSHER, "epp", False, None),
    ("hand", PUSHER, "built_up", False, ROUND_FOR_BELLY),
    ("hand", TRACTOR, "built_up", False, ROUND_FOR_BELLY),
    ("hand", TRACTOR, "epp", False, ROUND_FOR_BELLY),
    ("hand", PUSHER, "epp", True, ROUND_FOR_INSIDE),
    ("vertical", PUSHER, "epp", False, ROUND_FOR_BOOMS),  # the layout and wing count only for a hand launch
])
def test_only_a_hand_launched_epp_boom_end_pusher_gets_a_flat_pod(launch: str, layout: str, wing: str, inside: bool,
                                                                   reason: Optional[str]) -> None:
    assert round_pod_reason_for(launch, layout, wing, inside, 2.0) == reason


def test_the_belly_reason_stays_true_for_the_designs_that_stay_round() -> None:
    """The words a user reads may not say that no flat pod lands on its belly: the EPP pusher's does."""
    assert "does not exist" not in ROUND_FOR_BELLY
    assert "lands on its belly" in ROUND_FOR_BELLY and "EPP" in ROUND_FOR_BELLY


# --------------------------------------------------------------------------------------- live sizing ---
def test_g1_epp_hand_sizes_onto_a_flat_pod_with_a_pointed_nose() -> None:
    # Act
    sizing = _sized(G1_EPP_HAND)
    pod = sized_pod(sizing)
    # Assert
    assert sizing.launch_method == "hand" and sizing.gear_kind == "none"
    assert not pod.is_round and pod.nose_length_m == 0.0 and not pod.has_blunt_nose
    assert round_pod_reason(G1_EPP_HAND, sizing.mtow_kg) is None


@pytest.mark.parametrize("req", [G1_HAND_LAUNCH, BUILT_UP_PUSHER], ids=["g1_hand", "built_up_pusher"])
def test_every_other_hand_launched_design_stays_round_with_its_reason(req: OperationalRequirements) -> None:
    sizing = _sized(req)
    assert sizing.launch_method == "hand"
    assert sized_pod(sizing).is_round
    assert round_pod_reason(req, sizing.mtow_kg) == ROUND_FOR_BELLY


def test_the_runway_g1_stays_flat_and_blunt_with_its_steering_servo() -> None:
    # Arrange
    sizing = _sized(G1_ELECTRIC_FW)
    layout: AircraftLayout = layout_from_sizing(sizing)
    # Act
    names = controller_servos(layout, sizing.launch_method)
    # Assert
    assert not layout.pod.is_round and layout.pod.has_blunt_nose
    assert SERVO_NAME in names
    assert SERVO_NAME in output_numbers(layout, names, False, True)


def test_the_flat_pusher_asks_for_no_steering_servo_and_gets_its_outputs() -> None:
    """The crash a rule-only change met (`KeyError: 'steering'`): a flat pod with no wheels asks for no steering."""
    sizing = _sized(G1_EPP_HAND)
    layout: AircraftLayout = layout_from_sizing(sizing)
    names = controller_servos(layout, sizing.launch_method)
    assert SERVO_NAME not in names
    assert set(output_numbers(layout, names, False, False)) == set(names)


# ---------------------------------------------------------------------------------------- the closure ---
@pytest.fixture(scope="module")
def db(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return seed_database(tmp_path_factory.mktemp("db") / "catalog.db")


def test_the_g1_epp_hand_closure_runs_to_a_kit_or_a_refusal_in_words(db: Path) -> None:
    """Task 1 does not cure the kit (Tasks 2-8): the closure ends, on a flat pod, with a kit or a plain refusal."""
    from src.tools.as_built.closure import size_as_built  # noqa: PLC0415 (the CAD stack)

    closed = size_as_built(G1_EPP_HAND, None, A, S, db)
    assert not sized_pod(closed.sizing).is_round and not sized_pod(closed.sizing).has_blunt_nose
    assert closed.is_ready or (closed.refusal or "").strip()
    assert NO_ROUND_KIT not in (closed.refusal or "")
    # What it says on 2026-12-31 (Task 1): the boom-end motor touches before the belly pad; Task 2's skids cure it
    assert closed.refusal is not None and closed.refusal.startswith("EPP belly landing: cruise_motor strikes before the "
                                                                    "belly pad")
