"""The OML the packer checks parts against is its solids only (Task 7 re-baseline finding). OpenVSP's trimmed STEP
imports as a compound of wire-edge compounds plus the solid; OCC's boolean against that whole compound returns the
probe itself, so every part looked fully inside the OML: the GPS mast and GPS counted as two external interferences
at every wing station in every Docker run (never balanced), and the containment check could never fail."""

import gzip
from pathlib import Path
from typing import Final

import build123d as bd
import pytest

from src.tools.aero_cad.oml import load_oml
from src.tools.aero_cad.placed import overlap_volume_m3

# An OpenVSP oml.step of g1_epp_hand at its gust rating and default wing station (Docker, 2026-12-26, Task 13g: it
# replaced the retired g1_vtail's): pod 740 mm long, 106 mm across; wing from x = 0.222 m, 266 mm chord; V-tail from 0.660
REAL_OML_GZ: Final[Path] = Path(__file__).parent / "data" / "oml" / "g1_epp_hand_oml.step.gz"
ABOVE_POD: Final[tuple[float, float, float]] = (0.5, 0.0, 0.2)  # where the GPS sits: above the pod, below the fins
INSIDE_POD: Final[tuple[float, float, float]] = (0.4, 0.0, 0.0)
PROBE_M: Final[float] = 0.02


@pytest.fixture(scope="module")
def oml(tmp_path_factory: pytest.TempPathFactory) -> bd.Shape:
    path = tmp_path_factory.mktemp("oml") / "oml.step"
    path.write_bytes(gzip.decompress(REAL_OML_GZ.read_bytes()))
    return load_oml(path)


def _probe(at: tuple[float, float, float]) -> bd.Solid:
    return bd.Pos(*at) * bd.Box(PROBE_M, PROBE_M, PROBE_M)


def test_a_part_outside_the_real_oml_does_not_overlap_it(oml: bd.Shape) -> None:
    assert overlap_volume_m3(_probe(ABOVE_POD), oml) == pytest.approx(0.0, abs=1e-12)


def test_a_part_inside_the_real_oml_overlaps_it_fully(oml: bd.Shape) -> None:
    probe = _probe(INSIDE_POD)
    assert overlap_volume_m3(probe, oml) == pytest.approx(probe.volume, rel=1e-6)


def test_the_loaded_oml_is_its_solids(oml: bd.Shape) -> None:
    assert oml.solids() and oml.volume == pytest.approx(sum(s.volume for s in oml.solids()))
    assert len(oml.edges()) == len(bd.Compound(oml.solids()).edges())  # no loose wire edges left


def test_overlapping_solids_are_fused_so_volumes_never_double(tmp_path: Path) -> None:
    """An OML of several overlapping solids (an unfused wing and pod) is fused on load: a part in the overlap counts
    once, so a containment check cannot be fooled by summed intersections (review M4)."""
    mm = 1000.0
    pod = bd.Pos(0.0, 0.0, 0.0) * bd.Box(1.0 * mm, 0.2 * mm, 0.2 * mm)
    wing = bd.Pos(0.0, 0.0, 0.0) * bd.Box(0.3 * mm, 1.5 * mm, 0.05 * mm)
    path = tmp_path / "two_solids.step"
    bd.export_step(bd.Compound([pod, wing]), str(path))
    loaded = load_oml(path)
    probe = _probe((0.0, 0.0, 0.0))  # inside both solids
    assert overlap_volume_m3(probe, loaded) == pytest.approx(probe.volume, rel=1e-6)
    assert loaded.volume == pytest.approx((pod.volume + wing.volume - (0.3 * 0.2 * 0.05) * mm ** 3) / mm ** 3, rel=1e-6)
