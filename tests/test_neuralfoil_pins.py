"""Task 13r: three NeuralFoil figures sizing depends on, pinned. AeroSandbox published five releases between
2026-12-24 and 2026-12-28 and its results change between versions (from 4.2.10 / NeuralFoil 0.3.3 to 4.6.1 / 0.4.9
g1's plain sizing moved -0.44 % in mass and SD7037's CL_max +2.1 to +2.5 %: the AeroSandbox study, section 7). An
upgrade is a deliberate, re-baselined change; one that slips in changes these figures and fails here first."""

import pytest

from src.tools.sizing.aero_model import airfoil_polar

# (airfoil, Reynolds number, what) -> the figure at AeroSandbox 4.6.1 / NeuralFoil 0.4.9 (macOS venv and the Docker
# image agree to 1e-15 on these polars: the study's `polar_versions.py`)
PINNED: dict[tuple[str, float, str], float] = {
    ("sd7037", 1.5e5, "cl_max_2d"): 1.3429428468910156,  # g1's stall Reynolds number
    ("sd7037", 2.0e5, "cd_min"): 0.00895234133819782,  # g1's cruise Reynolds number
    ("mh32", 5.0e5, "cd_min"): 0.005405919464046743,  # g2's cruise Reynolds number
}
REL_TOL = 1e-9  # a model change moves these by a percent or more; arithmetic noise is far below this


@pytest.mark.parametrize(("airfoil", "reynolds", "what"), list(PINNED))
def test_neuralfoil_still_gives_the_pinned_figure(airfoil: str, reynolds: float, what: str) -> None:
    found = getattr(airfoil_polar(airfoil, reynolds), what)
    assert found == pytest.approx(PINNED[(airfoil, reynolds, what)], rel=REL_TOL), (
        f"{airfoil} {what} at Re {reynolds:.2g}: {found!r}; an AeroSandbox or NeuralFoil upgrade changes sizing's "
        "figures and needs the re-baseline (requirements.lock)")


# Review of Task 13r, M4: the lattice result that now places sizing's CG, pinned on the balance tests' wing and tail
# (SD7037, A 10, a 0.65 m tail arm; cruise CL 0.6 at 18 m/s and 500 m), at AeroSandbox 4.6.1. Linear algebra, not a
# fitted model: a looser tolerance than the polars' covers the last bits of another BLAS.
PINNED_NP_AFT_OF_WING_AC_MAC: float = 0.24090789583243938
LATTICE_REL_TOL = 1e-7


def test_the_lattice_still_gives_the_pinned_neutral_point() -> None:
    from src.tools.sizing.balance import sizing_balance
    from tests.test_sizing_balance import _geometry
    found = sizing_balance(_geometry(), "sd7037", 1.0, None, speed_ms=18.0, altitude_m=500.0, cl=0.6)
    assert found.np_aft_of_wing_ac_mac == pytest.approx(PINNED_NP_AFT_OF_WING_AC_MAC, rel=LATTICE_REL_TOL), (
        f"the lattice's neutral point is {found.np_aft_of_wing_ac_mac!r}: an AeroSandbox upgrade moves sizing's CG and "
        "needs the re-baseline (requirements.lock)")
