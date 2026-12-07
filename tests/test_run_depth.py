"""The run-depth choice: the "How thorough?" radio and "skip the simulated flight" map onto the two stage flags."""

import streamlit as st

from src.ui import run_depth
from src.ui.run_depth import depth_labels, skip_flight_hint, stage_flags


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
