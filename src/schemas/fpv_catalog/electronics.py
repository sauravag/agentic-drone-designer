"""Researched FPV electronics and ground kit (Task 7); every row and gap is recorded in
`docs/research/2026-12-03-fpv-electronics.md`."""

from typing import Final

from src.schemas.fpv_components import (FpvAntenna, FpvCamera, FpvFlightController, FpvGoggles, FpvGps, FpvReceiver,
                                        FpvVtx)

FPV_FLIGHT_CONTROLLERS: Final[tuple[FpvFlightController, ...]] = ()
FPV_GPS_UNITS: Final[tuple[FpvGps, ...]] = ()
FPV_RECEIVERS: Final[tuple[FpvReceiver, ...]] = ()
FPV_CAMERAS: Final[tuple[FpvCamera, ...]] = ()
FPV_VTXS: Final[tuple[FpvVtx, ...]] = ()
FPV_ANTENNAS: Final[tuple[FpvAntenna, ...]] = ()
FPV_GOGGLES: Final[tuple[FpvGoggles, ...]] = ()
# role -> why fewer than the required options were found.
ELECTRONICS_GAPS: Final[dict[str, str]] = {}
