"""EPP route-neutral outputs (spec 6.7): per-part STEP, root and tip DXFs, the build-sheet foam table, the report's
EPP estimates and hand-launch limits, stale-file cleanup, the viewer's foam group."""

import dataclasses
from pathlib import Path
from types import SimpleNamespace

import ezdxf
import pytest
from ezdxf import bbox as dxf_bbox

from src.schemas.fabrication import DEFAULT_FABRICATION

from src.tools.aero_cad.mesh_export import FOAM_STRUCTURE_NAME, _kit_parts
from src.tools.fabrication.foam_assumptions import epp_estimates
from src.tools.fabrication.foam_parts import HINGE_BEVEL_DEG
from src.tools.fabrication.kit_mass import kit_mass_items
from src.tools.fabrication.kit_export import build_sheet_text, export_kit, kit_solid_sets, remove_kit_files
from src.tools.fabrication.nesting import MM_PER_M, nest
from src.tools.fabrication.tubes import FOAM_CHANNEL_WALL_M
from tests.cad_helpers import RAPTOR_EPP_PUSHER_RATING_MS, EppCase, epp_case

SETTINGS = DEFAULT_FABRICATION
DIM_TOL_MM = 0.5


@pytest.fixture(scope="module")
def pusher(catalog: Path) -> EppCase:
    case = epp_case(catalog, "single_boom_vtail_pusher", SETTINGS, gust_rating_ms=RAPTOR_EPP_PUSHER_RATING_MS)
    assert case.kit is not None, case.refusal
    return case


@pytest.fixture(scope="module")
def exported(pusher: EppCase, tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("epp_run")
    export_kit(pusher.kit, SETTINGS, out)
    return out


def _foam_files(out: Path, pattern: str) -> list[Path]:
    return sorted((out / "kit" / "foam").glob(pattern))


def test_one_step_file_per_foam_part(pusher: EppCase, exported: Path) -> None:
    labels = sorted(p.label for p in pusher.kit.foam)
    assert labels and sorted(f.stem for f in _foam_files(exported, "*.step")) == labels
    assert all(f.stat().st_size > 0 for f in _foam_files(exported, "*.step"))


def test_root_and_tip_dxf_in_millimetres_with_channel_hinge_and_chord_line(pusher: EppCase, exported: Path) -> None:
    profiled = [p for p in pusher.kit.foam if p.root_profile is not None]
    assert profiled and len(_foam_files(exported, "*.dxf")) == 2 * len(profiled)
    assert not any(f.name.startswith(p.label) for p in pusher.kit.foam if p.root_profile is None
                   for f in _foam_files(exported, "*.dxf"))
    for part in profiled:
        for suffix, chord, face in (("-root", part.root_chord_m, part.root_profile),
                                    ("-tip", part.tip_chord_m, part.tip_profile)):
            doc = ezdxf.readfile(exported / "kit" / "foam" / f"{part.label}{suffix}.dxf")
            assert doc.units == ezdxf.units.MM
            msp = doc.modelspace()
            chord_line = [e for e in msp.query("LINE") if e.dxf.layer == "CHORD_REF"]
            assert len(chord_line) == 1
            assert abs(chord_line[0].dxf.end.x - chord * MM_PER_M) < DIM_TOL_MM
            outline = dxf_bbox.extents(msp.query('*[layer=="CUT_OUTER"]'))
            assert abs(outline.size.x - face.bounding_box().size.X * MM_PER_M) < DIM_TOL_MM
            hinge = [e for e in msp.query("LINE") if e.dxf.layer == "HINGE"]
            assert len(hinge) == (0 if part.hinge_fraction is None else 1)
            if hinge:
                assert abs(hinge[0].dxf.start.x - part.hinge_fraction * chord * MM_PER_M) < DIM_TOL_MM
    assert any(p.hinge_fraction is not None for p in profiled)
    panel = next(p for p in profiled if p.channel_od_m > 0.0)
    root = ezdxf.readfile(exported / "kit" / "foam" / f"{panel.label}-root.dxf").modelspace()
    assert list(root.query('*[layer=="CUT_INNER"]')), "the spar channel is on CUT_INNER"


def test_build_sheet_foam_table_columns(pusher: EppCase) -> None:
    text = build_sheet_text(pusher.kit, SETTINGS, nest(pusher.kit.parts, SETTINGS))
    for heading in ("## Foam parts", "## Foam assembly", "## Foam assumptions"):
        assert heading in text
    header = ("| Label | Density (kg/m³) | Volume (cm³) | Mass (g) | Span (mm) | Root chord (mm) | Tip chord (mm) "
              "| Channel (mm) |")
    assert header in text
    for part in pusher.kit.foam:
        assert f"| {part.label} | {part.density_kg_m3:g} |" in text
    assert f"{HINGE_BEVEL_DEG:g}°" in text and "Foam mass" in text
    assert "Foam parts" in text.split("## Summary")[1].split("## Parts")[0]  # the mass breakdown row


def test_foam_parts_are_in_the_kit_solids_and_viewer_group(pusher: EppCase) -> None:
    solids = kit_solid_sets(pusher.kit, SETTINGS)
    assert len(solids.foam) == len(pusher.kit.foam) and set(solids.foam) <= set(solids.all)
    result = SimpleNamespace(kit=pusher.kit, kit_items=tuple(kit_mass_items(pusher.kit, SETTINGS)))
    meshes = {m.name: m for m in _kit_parts(result, solids)}
    foam = meshes[FOAM_STRUCTURE_NAME]
    assert foam.group == "structure" and foam.positions and foam.indices
    assert abs(foam.mass_kg - sum(p.mass_kg for p in pusher.kit.foam)) < 1e-9


def test_profiles_have_the_leading_edge_at_x_zero(pusher: EppCase) -> None:
    """A profile is in its section's own frame (leading edge at the origin), so the chord line from (0, 0) is right:
    a panel's section starts at the leading edge, a control surface's at its hinge line."""
    for part in (p for p in pusher.kit.foam if p.root_profile is not None):
        for face, chord in ((part.root_profile, part.root_chord_m), (part.tip_profile, part.tip_chord_m)):
            expected = 0.0 if part.hinge_fraction is None or part.kind == "panel" else part.hinge_fraction * chord
            assert abs(face.bounding_box().min.X - expected) < 1e-3, part.label


def test_assembly_steps_cover_tail_roots_and_servo_only_with_ailerons(pusher: EppCase) -> None:
    text = build_sheet_text(pusher.kit, SETTINGS, nest(pusher.kit.parts, SETTINGS))
    assert "each tail panel to its clamp plate or root block" in text and "carries the wing pin and bolt" in text
    assert "aileron servo" in text and "positions shown in the 3D viewer" in text
    tail_foam = tuple(p for p in pusher.kit.foam if not p.label.startswith("FC-W"))
    tail_only = dataclasses.replace(pusher.kit, foam=tail_foam)
    assert "aileron servo" not in build_sheet_text(tail_only, SETTINGS, nest(pusher.kit.parts, SETTINGS))


def test_rerun_removes_stale_foam_files(pusher: EppCase, tmp_path: Path) -> None:
    export_kit(pusher.kit, SETTINGS, tmp_path)
    stale = tmp_path / "kit" / "foam" / "FP-OLD.step"
    stale.write_text("old")
    keep = tmp_path / "kit" / "foam" / "notes.txt"
    keep.write_text("mine")
    export_kit(pusher.kit, SETTINGS, tmp_path)
    assert not stale.exists() and keep.exists()
    remove_kit_files(tmp_path)
    assert _foam_files(tmp_path, "*.step") == [] and _foam_files(tmp_path, "*.dxf") == []
    keep.unlink()
    remove_kit_files(tmp_path)
    assert not (tmp_path / "kit" / "foam").exists()


def test_epp_estimates_match_the_model_constants() -> None:
    text = " ".join(epp_estimates(45.0, 60.0, SETTINGS))
    # K-26 sourced belly sink: 2.13 m/s (was 1.5 m/s); the crush strokes are cited as conservative (Xing et al. 2023)
    for expected in ("45 kg/m³", "60 kg/m³", "0.21 MPa", "0.3 MPa", "1.15", "2.13 m/s", "23.473(d)", "5° nose-up",
                     "50 %", "Xing et al.", "conservative", "true airspeed", f"{FOAM_CHANNEL_WALL_M * MM_PER_M:g} mm",
                     "sensitive"):
        assert expected in text, expected
    assert "unsourced" not in text
    assert "reference example" not in text  # a property of one design belongs in its results, not every report


def test_a_built_up_run_has_no_foam_files(tmp_path: Path) -> None:
    remove_kit_files(tmp_path)
    assert not (tmp_path / "kit").exists()
