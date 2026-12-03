"""Maker static thrust tables for FPV motor and propeller pairs (Task 6); every row is recorded in `docs/research/2026-12-03-fpv-propulsion.md`."""

from typing import Final

from src.schemas.fpv_references import ThrustTableRow

FPV_THRUST_TABLES: Final[tuple[ThrustTableRow, ...]] = ()
