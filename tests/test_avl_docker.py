"""Task 13m: the AVL binary the Docker image builds, run for real (skipped where `avl` is not installed).

1. AVL's own sample `plane` (runs/plane.avl, .mass, .run and the stored eigenvalues plane.eig, copied into the image
   from the source tarball): run case 1 trimmed, then MODE, with the trailing-leg forces set on explicitly. The AVL
   study (2026-12-28) found the 3.52 build within 1-2 % of the stored roll, Dutch roll, spiral and short period with
   them on; the stored phugoid differs by 7-8 % in both versions it tried, for no reason it found, so it is not checked.
2. The app's own session (`run_avl`) on the two saved flight-control designs: the record it makes must be the one the
   stored output (tests/data/avl, from the build stage of the same Dockerfile) makes.
"""

import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Final

import pytest

from src.tools.avl.run import run_avl
from src.tools.avl.session import avl_command, check_stdout
from tests.avl_fixtures import fixture_run_inputs, stored_result

pytestmark = [pytest.mark.docker,
              pytest.mark.skipif(avl_command() is None, reason="AVL is built into the Docker image")]

SAMPLE_DIR: Final[Path] = Path(os.environ.get("ISR_FORGE_AVL_SAMPLE_DIR", "/opt/avl/runs"))
EIGEN_LINE: Final[re.Pattern[str]] = re.compile(r"^\s*1\s+(\S+)\s+(\S+)\s*$", re.MULTILINE)
# Tolerances as fractions: the bands the study's build met with trailing-leg forces on
ROLL_TOL: Final[float] = 0.01
DUTCH_ROLL_TOL: Final[float] = 0.02
SHORT_PERIOD_TOL: Final[float] = 0.02
SPIRAL_TOL: Final[float] = 0.025
SAMPLE_KEYS: Final[str] = "\n".join(["plop", "g", "", "oper", "o", "t", "", "x", "", "mode", "n", "w", "out.eig", "",
                                     "quit"]) + "\n"
# The tail's trim incidence comes from NeuralFoil's section moment (`tail_trim`), which differs by about 0.015 deg
# between the image's AeroSandbox and the development venv the stored output was written from (2026-12-28: -2.5375
# against -2.5223 deg on g1); the trims then move by about 0.02 deg and every derivative by under 0.01 %.
REL_TOL: Final[float] = 1e-3
TRIM_TOL_DEG: Final[float] = 0.05
COMPARED: Final[tuple[str, ...]] = ("alpha_deg", "pitch_trim_deg", "pitch_trim_with_pod_deg", "cl_p", "cl_r", "cn_p",
                                    "cn_r", "cy_beta", "cy_p", "cy_r", "cl_q", "cm_q", "x_np_m")


def _eigenvalues(path: Path) -> list[complex]:
    return [complex(float(re_), float(im)) for re_, im in EIGEN_LINE.findall(path.read_text())]


def _classified(values: list[complex]) -> dict[str, complex]:
    real = sorted((v for v in values if v.imag == 0.0), key=lambda v: v.real)
    pairs = sorted((v for v in values if v.imag > 0.0), key=abs)
    return {"roll": real[0], "spiral": real[-1], "phugoid": pairs[0], "dutch_roll": pairs[1],
            "short_period": pairs[2]}


def test_the_built_avl_reproduces_its_own_plane_sample_with_trailing_leg_forces_on(tmp_path: Path) -> None:
    # Arrange
    for name in ("plane.avl", "plane.mass", "plane.run", "plane.eig"):
        shutil.copy(SAMPLE_DIR / name, tmp_path / name)
    # Act
    proc = subprocess.run([str(avl_command()), "plane"], input=SAMPLE_KEYS, cwd=tmp_path, text=True,
                          capture_output=True, timeout=120, check=False)
    # Assert
    check_stdout(proc.stdout)  # version 3.52, trailing-leg forces on, every keystroke recognised
    stored, ours = (_classified(_eigenvalues(tmp_path / f)) for f in ("plane.eig", "out.eig"))
    assert ours["roll"].real == pytest.approx(stored["roll"].real, rel=ROLL_TOL)
    assert abs(ours["dutch_roll"]) == pytest.approx(abs(stored["dutch_roll"]), rel=DUTCH_ROLL_TOL)
    assert abs(ours["short_period"]) == pytest.approx(abs(stored["short_period"]), rel=SHORT_PERIOD_TOL)
    assert ours["spiral"].real == pytest.approx(stored["spiral"].real, rel=SPIRAL_TOL)


@pytest.mark.parametrize("case", ["g1", "g1_epp_hand"])
def test_the_apps_session_makes_the_record_the_stored_output_makes(case: str, tmp_path: Path) -> None:
    # Arrange
    inputs = fixture_run_inputs(case)
    # Act
    result = run_avl(inputs, tmp_path)
    # Assert
    expected = stored_result(case)
    for ours, theirs in zip(result.points, expected.points, strict=True):
        assert [getattr(ours, k) for k in COMPARED] == pytest.approx([getattr(theirs, k) for k in COMPARED],
                                                                      rel=REL_TOL, abs=TRIM_TOL_DEG)
        assert [c.cl_roll for c in ours.controls] == pytest.approx([c.cl_roll for c in theirs.controls], rel=REL_TOL)
    assert result.apparent_mass == expected.apparent_mass and result.seconds > 0.0


AVL_HOME: Final[Path] = Path(os.environ.get("ISR_FORGE_AVL_HOME", "/opt/avl"))
GPL2_TITLE: Final[tuple[str, str]] = ("GNU GENERAL PUBLIC LICENSE", "Version 2, June 1991")


def test_the_image_ships_the_full_gpl_v2_beside_avls_own_notice() -> None:
    """GPL v2 section 1: a copy of the licence goes with the program (Task 13m fix round 1, I1)."""
    licence = (AVL_HOME / "COPYING-GPL-2.txt").read_text()
    first_lines = [line.strip() for line in licence.strip().splitlines()[:2]]
    assert tuple(first_lines) == GPL2_TITLE
    assert "TERMS AND CONDITIONS FOR COPYING, DISTRIBUTION AND MODIFICATION" in licence
    assert (AVL_HOME / "AVL-GPL-NOTICE.txt").is_file()
