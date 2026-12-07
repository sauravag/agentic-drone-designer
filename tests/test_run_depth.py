"""The run-depth choice: the "How thorough?" radio and "skip the simulated flight" map onto the two stage flags."""

import streamlit as st

from src.ui import run_depth
from src.ui.agent_service import AgentRunView
from src.ui.run_depth import depth_flags, depth_labels, depth_widget_values, run_depth_of, skip_flight_hint, stage_flags


def test_stage_flags_map_depth_and_skip() -> None:
    assert stage_flags("quick", False, True, True) == (False, False)
    assert stage_flags("full", False, True, True) == (True, True)
    assert stage_flags("full", True, True, True) == (True, False)
    assert stage_flags("full", False, False, False) == (False, False)


def test_the_full_label_drops_the_flight_when_sitl_is_missing() -> None:
    assert depth_labels(True, True)["full"] == "Full design with simulated flight (minutes)"
    assert depth_labels(False, False)["full"] == "Full design with simulated flight (minutes)"  # host: greyed
    assert depth_labels(True, False) == {"quick": "Quick check (seconds)", "full": "Full design (minutes)"}


def test_skip_flight_hint_names_what_is_missing() -> None:
    assert skip_flight_hint(True, True) is None
    assert "docker compose up ui" in skip_flight_hint(False, False)
    hint = skip_flight_hint(True, False)
    assert "SITL" in hint and "docker" not in hint.lower()


def test_current_stages_reads_the_stage_keys(monkeypatch) -> None:
    monkeypatch.setattr(st, "session_state", {run_depth.WITH_AERO_CAD_KEY: False, run_depth.WITH_SITL_KEY: True})
    assert run_depth.current_stages() == (False, False)  # the flight never runs without aero + CAD
    monkeypatch.setattr(st, "session_state", {run_depth.WITH_AERO_CAD_KEY: True, run_depth.WITH_SITL_KEY: True})
    assert run_depth.current_stages() == (True, True)


def test_run_depth_of_reads_the_stamped_stages() -> None:
    def view(stages: object) -> AgentRunView:
        return AgentRunView("error", run_stages=stages)  # cad / fcs stay None: they must not be consulted

    assert run_depth_of(view({"aero_cad": False, "sitl": False})) == "quick"
    assert run_depth_of(view({"aero_cad": True, "sitl": False})) == "full_no_flight"
    assert run_depth_of(view({"aero_cad": True, "sitl": True})) == "full"
    assert run_depth_of(view(None)) is None  # an older run does not say: never guessed from cad / fcs


def test_depth_widget_values_round_trip() -> None:
    assert depth_widget_values("quick", True, True) == {"run_depth": "quick"}  # the skip box means nothing at the quick depth
    assert depth_widget_values("full_no_flight", True, True) == {"run_depth": "full", "skip_flight": True}
    assert depth_widget_values("full", True, True) == {"run_depth": "full", "skip_flight": False}
    for depth in ("quick", "full_no_flight", "full"):
        values = depth_widget_values(depth, True, True)
        assert stage_flags(values["run_depth"], values.get("skip_flight", False), True, True) == depth_flags(depth)


def test_depth_widget_values_never_override_a_control_the_page_forces() -> None:
    assert depth_widget_values("full", aero_available=False, sitl_available=False) == {}  # host: radio greyed
    assert depth_widget_values("full", aero_available=True, sitl_available=False) == {"run_depth": "full"}
    assert depth_widget_values("full_no_flight", aero_available=True, sitl_available=False) == {"run_depth": "full"}
