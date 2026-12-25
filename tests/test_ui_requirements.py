"""Start path and requirements box tests.

The page offers one start path: the example picker, then the "Fill in the requirements" / "Describe it in words"
tabs, the "How thorough?" choice, the Advanced section and the Design aircraft button. The requirements box is a
live fragment, not a form, and holds:
- the mission name;
- Payload, Mission, Envelope and Avionics columns;
- configuration.
"""

from pathlib import Path
from typing import Any, Final

import pytest

from src import pipeline
from src.ui.session_keys import LAST_RUN_KEY
from src.ui.examples import EXAMPLE_MISSIONS
from tests.ui_helpers import quick as _quick

APP_PATH = Path(__file__).resolve().parents[1] / "src" / "ui" / "app.py"
ZT30 = "SIYI ZT30"
G2 = list(EXAMPLE_MISSIONS)[1]


def _app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    from streamlit.testing.v1 import AppTest

    from src.ui import agent_service

    monkeypatch.setattr(agent_service, "llm_problem", lambda: "no LLM in this test")
    monkeypatch.setenv("ISR_FORGE_OUTPUTS", str(tmp_path / "outputs"))
    monkeypatch.setenv("ISR_FORGE_DB", str(tmp_path / "catalog.db"))
    at = AppTest.from_file(str(APP_PATH), default_timeout=300)
    at.run()
    assert not at.exception
    return at


def _pick(at: Any, model: str) -> None:
    at.selectbox(key="payload_model").set_value(model)
    at.run()
    assert not at.exception


def test_the_page_offers_one_start_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    at = _app(tmp_path, monkeypatch)
    assert at.selectbox(key="preset").label == "Start from an example"
    assert [t.label for t in at.tabs][:2] == ["Fill in the requirements", "Describe it in words"]
    assert at.radio(key="run_depth").options == ["Quick check (seconds)",
                                                 "Full design with simulated flight (minutes)"]
    assert any(e.label == "Advanced" for e in at.expander)
    assert at.checkbox(key="skip_flight").label == "skip the simulated flight"
    assert at.checkbox(key="show_log").label == "show technical log"
    assert {"Payload", "Mission", "Envelope", "Avionics"} <= {s.value for s in at.subheader}


def test_the_depth_radio_is_greyed_on_the_host_with_the_docker_hint(tmp_path: Path,
                                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pipeline, "aero_cad_available", lambda: False)  # the host: no OpenVSP, no SITL
    monkeypatch.setattr(pipeline, "sitl_available", lambda: False)
    at = _app(tmp_path, monkeypatch)
    depth = at.radio(key="run_depth")
    assert depth.disabled
    assert depth.help == "Only the quick check runs here; the full design needs the Docker image: docker compose up ui"
    skip = at.checkbox(key="skip_flight")
    assert skip.disabled and skip.value
    assert "docker compose up ui" in skip.help


def test_without_sitl_the_flight_is_skipped_and_the_hint_names_sitl(tmp_path: Path,
                                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pipeline, "aero_cad_available", lambda: True)  # OpenVSP here, ArduPilot SITL missing
    monkeypatch.setattr(pipeline, "sitl_available", lambda: False)
    at = _app(tmp_path, monkeypatch)
    skip = at.checkbox(key="skip_flight")
    assert skip.disabled and skip.value
    assert "SITL" in skip.help and "docker" not in skip.help.lower()
    assert at.radio(key="run_depth").options == ["Quick check (seconds)", "Full design (minutes)"]
    assert at.session_state["with_aero_cad"] is True and at.session_state["with_sitl"] is False


def test_model_change_fills_mass_and_power(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    at = _app(tmp_path, monkeypatch)
    _pick(at, ZT30)
    assert at.number_input(key="payload_mass_kg").value == pytest.approx(0.854)
    assert at.number_input(key="payload_power_w").value == pytest.approx(9.0)
    assert any("datasheet values" in c.value for c in at.caption)


def test_edited_mass_persists_across_reruns(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    at = _app(tmp_path, monkeypatch)
    _pick(at, ZT30)
    at.number_input(key="payload_mass_kg").set_value(1.0)
    at.run()
    at.number_input(key="cruise_speed_ms").set_value(25.0)
    at.run()
    assert at.number_input(key="payload_mass_kg").value == pytest.approx(1.0)
    assert at.selectbox(key="payload_model").value == ZT30


def test_switch_to_custom_keeps_numbers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    at = _app(tmp_path, monkeypatch)
    _pick(at, ZT30)
    _pick(at, "custom")
    assert at.number_input(key="payload_mass_kg").value == pytest.approx(0.854)
    assert at.number_input(key="payload_power_w").value == pytest.approx(9.0)


def test_preset_resets_payload_model(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    at = _app(tmp_path, monkeypatch)
    _pick(at, ZT30)
    at.selectbox(key="preset").set_value(G2)
    at.run()
    assert at.selectbox(key="payload_model").value == "custom"
    assert at.number_input(key="payload_mass_kg").value == pytest.approx(EXAMPLE_MISSIONS[G2].payload_mass_kg)


def test_ark_greys_jetson_in_box(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    at = _app(tmp_path, monkeypatch)
    at.selectbox(key="flight_controller").set_value("ark_jetson_pab")
    at.run()
    assert at.checkbox(key="companion_computer_ark").disabled and at.checkbox(key="companion_computer_ark").value
    assert any("A description sets its own avionics." in c.value for c in at.caption)


def test_design_aircraft_runs_named_model(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    at = _app(tmp_path, monkeypatch)
    _quick(at)
    _pick(at, ZT30)
    at.button(key="submit").click()
    at.run()
    assert not at.exception
    assert any("Payload: SIYI ZT30 (0.854 kg, 9 W)" in c.value for c in at.caption)
    parts = next(df.value for df in at.dataframe if "Item" in df.value.columns)
    assert ZT30 in parts["Item"].tolist()


VTAIL_PRESET = "G1 V-tail pusher fixed-wing (reference)"
VTAIL = "single_boom_vtail_pusher"


def test_layout_select_offers_the_built_layouts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from src.schemas.requirements import ENABLED_LAYOUTS

    at = _app(tmp_path, monkeypatch)
    layout = at.selectbox(key="airframe_layout")
    assert layout.label == "Airframe layout" and layout.value == "pod_boom_tractor"
    assert set(layout.options) == {"Pod-and-boom tractor", "Single-boom V-tail pusher"}
    assert {name for name, _ in ENABLED_LAYOUTS} == {"pod_boom_tractor", VTAIL}


def test_vtail_preset_sets_the_layout_and_the_form_runs_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    at = _app(tmp_path, monkeypatch)
    _quick(at)
    at.selectbox(key="preset").set_value(VTAIL_PRESET)
    at.run()
    assert at.selectbox(key="airframe_layout").value == VTAIL
    at.button(key="submit").click()
    at.run()
    assert not at.exception
    tables = [t.value for t in (*at.table, *at.dataframe)]
    assert any("Single-boom V-tail pusher" in table.to_string() for table in tables)


def _set(at: Any, key: str, value: Any) -> None:
    widget = at.selectbox(key=key) if key in {s.key for s in at.selectbox} else at.number_input(key=key)
    widget.set_value(value)
    at.run()
    assert not at.exception


def test_wing_material_select_disabled_unless_hand_and_built_layout(tmp_path: Path,
                                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    at = _app(tmp_path, monkeypatch)
    assert at.selectbox(key="wing_material").disabled  # the first example is a runway fixed-wing
    assert all(box.disabled for box in (at.number_input(key="hand_launch_max_mtow_kg"),
                                        at.number_input(key="hand_launch_max_stall_speed_ms")))
    at.selectbox(key="preset").set_value("G1 hand-launched fixed-wing (reference)")
    at.run()
    assert not at.exception
    assert not at.selectbox(key="wing_material").disabled
    assert not at.number_input(key="hand_launch_max_mtow_kg").disabled
    _set(at, "wing_material", "epp")
    assert at.selectbox(key="wing_material").value == "epp"
    _set(at, "launch_method", "runway")  # leaving the hand launch greys the select and resets it
    assert at.selectbox(key="wing_material").disabled and at.selectbox(key="wing_material").value == "built_up"


def test_hand_limit_boxes_show_the_defaults_and_form_keeps_them_unedited(tmp_path: Path,
                                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    from src.ui import presenters

    at = _app(tmp_path, monkeypatch)
    assert at.number_input(key="hand_launch_max_mtow_kg").value == pytest.approx(9.07)
    assert at.number_input(key="hand_launch_max_stall_speed_ms").value == pytest.approx(8.33, abs=0.005)
    values = presenters.form_defaults(next(iter(EXAMPLE_MISSIONS.values())))
    req, errors = presenters.parse_form(values)
    assert errors == [] and req is not None and req.hand_launch_max_mtow_kg is None
    edited, _ = presenters.parse_form({**values, "hand_launch_max_stall_speed_ms": 7.0})
    assert edited is not None and edited.hand_launch_max_stall_speed_ms == 7.0


# The G1 V-tail example as sized by size_as_built (no Jetson). Task 6c2: 4.857 -> 4.868, the overwrap lap grew
# 32.0 -> 43.6 mm: overwrap joiner lap sized on the DP460 composite row, 6.89 MPa, not the aluminium round-down
# 15 MPa (user decision 2026-12-17). Gust-flutter Task 17: 4.868 -> 5.1286, the V_C wing gust (Task 6) gives the
# 16x14 root a 14x12 insert and the 14x12 member a 12x10 insert (it closes cycle-resolved on its kit). Payload placement
# (master) moved it 4.857 -> 4.844 kg (its 1 kg Custom payload inside the pod), then Task 11c to the NextVision Raptor
# (0.64 kg, an external chin gimbal), 3.6769 kg on its kit. Master merge: the Raptor V-tail under the V_C gust settles
# on its kit at 3.7713 kg (merge-logs/probe-refs.log). A full run's CAD re-run sizes on the built kit on top of this
# figure, so the README's reference table can show a different MTOW for the same example.
G1_VTAIL_REFERENCE_MTOW_KG: Final[float] = 3.7713


@pytest.mark.xfail(strict=True, reason="Task 17: 3.7713 kg is the round g1_vtail's")
def test_vtail_example_from_the_picker_sizes_to_its_reference_mtow(tmp_path: Path,
                                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    at = _app(tmp_path, monkeypatch)
    at.selectbox(key="preset").set_value(VTAIL_PRESET)
    at.run()
    at.button(key="submit").click()
    at.run()
    assert not at.exception
    view = at.session_state[LAST_RUN_KEY]
    assert view.requirements == EXAMPLE_MISSIONS[VTAIL_PRESET]
    assert view.sizing.mtow_kg == pytest.approx(G1_VTAIL_REFERENCE_MTOW_KG, abs=1e-3)


def test_the_depth_controls_feed_the_stage_flags_of_the_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from src.ui import agent_service

    monkeypatch.setattr(pipeline, "aero_cad_available", lambda: True)  # the Docker image: every stage can run
    monkeypatch.setattr(pipeline, "sitl_available", lambda: True)
    calls: list[tuple[object, object]] = []

    def fake_run(*args: object, **kwargs: object) -> object:
        calls.append((kwargs["with_aero_cad"], kwargs["with_sitl"]))
        return agent_service.AgentRunView("error", message="stop")  # never touches the toolchain

    monkeypatch.setattr(agent_service, "run", fake_run)
    at = _app(tmp_path, monkeypatch)
    assert at.radio(key="run_depth").value == "full" and not at.checkbox(key="skip_flight").value
    at.button(key="submit").click()
    at.run()
    at.checkbox(key="skip_flight").check()
    at.button(key="submit").click()
    at.run()
    at.radio(key="run_depth").set_value("quick")
    at.button(key="submit").click()
    at.run()
    assert not at.exception
    assert calls == [(True, True), (True, False), (False, False)]


RAW_LINE: Final[str] = "[Tool] raw tool-call line for the log test"


def _progress_lines(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, show_log: bool) -> list[str]:
    """Run Design aircraft with a fake run that reports one raw tool line; return the markdown text drawn."""
    from src.ui import agent_service

    def fake_run(*args: object, **kwargs: Any) -> object:
        kwargs["progress"](RAW_LINE)
        return agent_service.AgentRunView("error", message="stop")

    monkeypatch.setattr(agent_service, "run", fake_run)
    at = _app(tmp_path, monkeypatch)
    if show_log:
        at.checkbox(key="show_log").check()
    at.button(key="submit").click()
    at.run()
    assert not at.exception
    return [m.value for m in at.markdown]



def test_show_technical_log_writes_the_raw_lines(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert RAW_LINE not in _progress_lines(tmp_path, monkeypatch, show_log=False)
    assert RAW_LINE in _progress_lines(tmp_path / "log", monkeypatch, show_log=True)


# ------------------------------------------------------------ sensor type (Task 9) ---
def test_sensor_type_select_round_trips() -> None:
    from src.ui.presenters import form_defaults, parse_form
    from tests.reference_designs import G1_CUSTOM_PAYLOAD
    g1 = G1_CUSTOM_PAYLOAD  # the sensor type is a Custom payload's choice (G1 itself carries the named Raptor)
    assert form_defaults(g1)["payload_sensor_type"] == "unstated"
    req, errors = parse_form({**form_defaults(g1), "payload_sensor_type": "hyperspectral"})
    assert not errors and req is not None and req.payload_sensor_type == "hyperspectral"
    req, _ = parse_form(form_defaults(g1))
    assert req is not None and req.payload_sensor_type is None


def test_named_model_drops_a_stale_sensor_type() -> None:
    from src.ui.presenters import form_defaults, parse_form
    from tests.reference_designs import G1_EPP_HAND
    req, errors = parse_form({**form_defaults(G1_EPP_HAND), "payload_sensor_type": "multispectral"})
    assert not errors and req is not None and req.payload_sensor_type is None


def test_every_sensor_type_has_plain_words() -> None:
    from src.ui.form_choices import SENSOR_TYPES
    from src.ui.plain_labels import CHOICE_LABELS, SENSOR_TYPE_WORDS
    assert set(SENSOR_TYPE_WORDS) == set(SENSOR_TYPES) and CHOICE_LABELS["payload_sensor_type"] is SENSOR_TYPE_WORDS
    assert all("_" not in label for label in SENSOR_TYPE_WORDS.values())


def test_a_bad_sensor_type_is_a_labelled_field_error() -> None:
    from src.ui.presenters import form_defaults, parse_form
    from tests.reference_designs import G1_CUSTOM_PAYLOAD
    req, errors = parse_form({**form_defaults(G1_CUSTOM_PAYLOAD), "payload_sensor_type": "radar"})
    assert req is None and errors[0].startswith("Sensor type (Custom payload):")


def test_a_sheet_without_payload_model_keeps_a_stated_sensor() -> None:
    from src.ui.presenters import form_defaults, parse_form
    values = {k: v for k, v in form_defaults(EXAMPLE_MISSIONS[next(iter(EXAMPLE_MISSIONS))]).items()
                if k != "payload_model"}
    req, errors = parse_form({**values, "payload_sensor_type": "multispectral"})
    assert not errors and req is not None and req.payload_sensor_type == "multispectral"


def test_a_dropped_sensor_is_explained() -> None:
    from src.ui.presenters import SENSOR_DROPPED_NOTE, dropped_sensor_note, form_defaults
    from tests.reference_designs import G1_EPP_HAND
    from tests.reference_designs import G1_CUSTOM_PAYLOAD
    named = {**form_defaults(G1_EPP_HAND), "payload_sensor_type": "multispectral"}
    assert dropped_sensor_note(named) == SENSOR_DROPPED_NOTE and "_" not in SENSOR_DROPPED_NOTE
    assert dropped_sensor_note({**named, "payload_sensor_type": "unstated"}) is None
    assert dropped_sensor_note(form_defaults(G1_EPP_HAND)) is None
    custom = {**form_defaults(G1_CUSTOM_PAYLOAD), "payload_sensor_type": "multispectral"}
    assert dropped_sensor_note(custom) is None
