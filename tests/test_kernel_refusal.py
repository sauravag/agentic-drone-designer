"""A part whose solid the geometry kernel cannot build makes its kit not ready, naming the part; it does not fail the whole
design run, and a programming error still goes up (rb-faults review I3, 2026-12-29)."""

import dataclasses

import pytest

pytest.importorskip("build123d")
from OCP.Standard import Standard_ConstructionError  # noqa: E402
from OCP.StdFail import StdFail_NotDone  # noqa: E402

from src.tools.fabrication import joint_scene  # noqa: E402
from src.tools.fabrication.flat_wing_box import choose_box, with_box_report  # noqa: E402
from src.tools.fabrication.tubes import plate_loads  # noqa: E402
from tests.pod_fixtures import S, flat_kit  # noqa: E402


def _again(built):
    loads = plate_loads(built.sizing, S)
    chosen = choose_box(built.sizing, built.layout, built.kit.spar, (), S, loads)
    bare = dataclasses.replace(built.kit, notes=(), side_plates=None, tabs=None)
    return with_box_report(bare, built.layout, chosen, (), loads, S)


@pytest.mark.parametrize("error", [StdFail_NotDone("BRep_API: command not done"),
                                   Standard_ConstructionError("gp_Dir() - input vector has zero norm")])
def test_a_solid_the_kernel_cannot_build_is_a_kit_not_ready_naming_the_part(monkeypatch, error):
    built = flat_kit("g1")
    solid = joint_scene.part_solid

    def broken(part, settings):
        if part.label == "WM-R":
            raise error
        return solid(part, settings)
    monkeypatch.setattr(joint_scene, "part_solid", broken)
    report = _again(built).side_plates
    assert report is not None and not report.is_ready
    assert "WM-R" in (report.fault or "") and "could not be built" in (report.fault or "")


def test_a_programming_error_in_a_solid_still_goes_up(monkeypatch):
    built = flat_kit("g1")

    def broken(part, settings):
        raise AttributeError("a field")
    monkeypatch.setattr(joint_scene, "part_solid", broken)
    with pytest.raises(AttributeError):
        _again(built)
