"""The pod as saved (`schemas/pod.py`) and read back (`tools/sizing/pod_record.py`), records from before it included."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from src.schemas.pod import PodRecord
from src.schemas.state import CADArtifacts, SizingOutput
from src.tools.sizing.pod_record import built_pod, cad_pod, record_of, sized_pod
from src.tools.sizing.pod_shape import PodShape

DATA = Path(__file__).parent / "data"
OLD_SIZINGS: tuple[str, ...] = ("flight_control/legacy_g1", "flight_control/g1", "saved_records/master_g3")
FLAT = PodShape.flat(0.116, 0.097, 0.68)


def _json(record: str, name: str) -> dict:
    return json.loads((DATA / record / f"{name}.json").read_text())


def _sizing(record: str) -> SizingOutput:
    return SizingOutput.model_validate(_json(record, "sizing"))


def _cad(record: str) -> CADArtifacts:
    return CADArtifacts.model_validate(_json(record, "cad"))


@pytest.mark.parametrize("record", OLD_SIZINGS)
def test_an_old_record_reads_as_its_round_pod(record: str) -> None:
    saved = _json(record, "sizing")
    pod = sized_pod(_sizing(record))
    assert pod.is_round and pod.width_m == saved["fuselage_diameter_m"] and pod.length_m == saved["fuselage_length_m"]


def test_an_old_built_pod_needs_both_of_its_sizes() -> None:
    sizing = _sizing("flight_control/legacy_g1")
    whole = sizing.model_copy(update={"built_pod_diameter_m": 0.162, "built_pod_length_m": 0.809})
    half = sizing.model_copy(update={"built_pod_diameter_m": 0.162, "built_pod_length_m": None})
    assert built_pod(whole) == PodShape.round_pod(0.162, 0.809)
    assert built_pod(half) is None and built_pod(sizing.model_copy(update={"built_pod_diameter_m": None})) is None


def test_an_old_cad_pod_comes_from_whichever_old_fields_it_has() -> None:
    bare = _cad("flight_control/legacy_g1").model_copy(
        update={"built_pod_m": None, "fuselage_diameter_m": None, "fuselage_length_m": None})
    assert cad_pod(bare) is None
    packed = bare.model_copy(update={"built_pod_m": (0.162, 0.809)})
    drawn = bare.model_copy(update={"fuselage_diameter_m": 0.170, "fuselage_length_m": 0.820})
    assert cad_pod(packed) == PodShape.round_pod(0.162, 0.809)
    assert cad_pod(drawn) == PodShape.round_pod(0.170, 0.820)


def test_a_saved_pod_wins_over_the_old_fields_and_survives_json() -> None:
    record = record_of(FLAT)
    sizing = _sizing("flight_control/g1").model_copy(update={"pod": record, "built_pod": record})
    back = SizingOutput.model_validate_json(sizing.model_dump_json())
    assert sized_pod(back) == FLAT and built_pod(back) == FLAT
    cad = _cad("flight_control/g1").model_copy(update={"pod": record})
    assert cad_pod(CADArtifacts.model_validate_json(cad.model_dump_json())) == FLAT


def test_a_round_pod_survives_its_record_exactly() -> None:
    pod = PodShape.round_pod(0.1623456789, 0.8091234567)
    sizing = _sizing("flight_control/g1").model_copy(update={"pod": record_of(pod)})
    assert sized_pod(SizingOutput.model_validate_json(sizing.model_dump_json())) == pod


@pytest.mark.parametrize("record", OLD_SIZINGS)
def test_a_sizing_without_a_pod_record_dumps_unchanged(record: str) -> None:
    dumped = json.loads(_sizing(record).model_dump_json())
    assert "pod" not in dumped and "built_pod" not in dumped
    assert dumped["fuselage_diameter_m"] == _json(record, "sizing")["fuselage_diameter_m"]


def test_a_cad_record_without_a_pod_dumps_unchanged() -> None:
    dumped = json.loads(_cad("flight_control/g1").model_dump_json())
    assert "pod" not in dumped and "x_cg_m" in dumped


@pytest.mark.parametrize("bad", [
    {"width_m": 0.0}, {"height_m": -0.1}, {"length_m": float("inf")}, {"corner_radius_m": float("nan")},
    {"corner_radius_m": 0.0486}, {"depth_m": 0.1}])
def test_a_bad_saved_pod_is_refused_when_it_loads(bad: dict[str, float]) -> None:
    good = {"width_m": 0.116, "height_m": 0.097, "corner_radius_m": 0.012, "length_m": 0.68}
    assert PodRecord(**good).width_m == 0.116
    with pytest.raises(ValidationError):
        PodRecord(**{**good, **bad})
