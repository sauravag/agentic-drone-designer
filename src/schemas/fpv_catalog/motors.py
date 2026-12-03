"""Researched FPV motors (Task 6); every row and gap is recorded in `docs/research/2026-12-03-fpv-propulsion.md`."""

from typing import Final

from src.schemas.fpv_components import FpvMotor

FPV_MOTORS: Final[tuple[FpvMotor, ...]] = ()
# (role, prop size in) -> why fewer than the required options were found; covers the motor, propeller and pack roles.
PROPULSION_GAPS: Final[dict[tuple[str, int], str]] = {}
