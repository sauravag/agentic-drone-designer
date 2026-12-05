"""The FPV parts list (plan Task 12): the sized parts taken by name from the catalogue database, plus the ground kit.

- Every part is loaded with `load_fpv_part`, so it is validated again and its price text comes from the live price
  list (the catalogue's one price path, ruling FR-4); an unknown name raises ComponentNotFoundError.
- The goggles are the lightest in the database (ground kit, not in the air mass), or None with a note.
- The notes carry every item the sizing left out (wiring, the motor mass basis, unpublished draws) and every part
  the price list does not price, each as a "left out / not counted" line: counted, never estimated or invented.
"""

from pathlib import Path
from typing import Callable, Final, Optional, TypeVar, cast

from pydantic import BaseModel

from src.schemas.avionics_catalog import PRICE_NOT_FOUND
from src.schemas.fpv_components import (FpvAntenna, FpvCamera, FpvEsc, FpvFlightController, FpvGoggles, FpvGps,
                                        FpvMotor, FpvPack, FpvPart, FpvPropeller, FpvReceiver, FpvVtx)
from src.schemas.fpv_references import CommercialFrame
from src.schemas.fpv_state import FpvBOM, FpvSizingOutput
from src.schemas.payload_catalog import QUOTE_ONLY
from src.tools.cost.price_list import PriceList, catalogue_price_list
from src.tools.database.fpv_seed import load_fpv_part, load_fpv_parts

__all__ = ["NOT_COUNTED", "NO_GOGGLES_NOTE", "lightest_goggles", "price_notes", "select_fpv_bom"]

NOT_COUNTED: Final[str] = "left out / not counted"  # the prefix of every line for an item the run does not count
NO_GOGGLES_NOTE: Final[str] = "goggles: none in the catalogue database, so the ground kit is not listed"
GOGGLES_NOTE: Final[str] = "goggles {name}: ground kit, the lightest in the catalogue; not in the air mass"
FRAME_NOTE: Final[str] = "frame {name}: the phase-1 mass stand-in, not a part to buy (not priced)"
PRICE_COUNT_NOTE: Final[str] = ("price list: {priced} of {total} parts priced (unit prices; the cost estimate is a "
                                "later step)")
QUANTITY_NOTE: Final[str] = ("quantities: {rotors} x {motor} and {rotors} x {propeller} (one per rotor; spares not "
                              "counted), every other part x 1")
UNPRICED_MARKERS: Final[frozenset[Optional[str]]] = frozenset({None, PRICE_NOT_FOUND, QUOTE_ONLY})  # no figure

PartT = TypeVar("PartT", bound=BaseModel)


def _loader(db_path: Path, prices: Optional[PriceList]) -> Callable[[str, str, type[PartT]], PartT]:
    """`load(table, name, model)`: one named part, typed as `model`, priced from `prices`."""
    def load(table: str, name: str, model: type[PartT]) -> PartT:
        return cast(PartT, load_fpv_part(db_path, table, name, prices))
    return load


def lightest_goggles(db_path: Path, prices: Optional[PriceList]) -> Optional[FpvGoggles]:
    """The lightest goggles in the database (names break ties), or None when the table is empty."""
    goggles = cast(list[FpvGoggles], load_fpv_parts(db_path, "fpv_goggles", prices))
    return min(goggles, key=lambda g: (g.mass_kg, g.name), default=None)


def _parts(db_path: Path, sizing: FpvSizingOutput, prices: Optional[PriceList]) -> dict[str, Optional[BaseModel]]:
    """Every sized part, by the FpvBOM field it fills, priced from `prices`."""
    load = _loader(db_path, prices)
    gps: Optional[FpvGps] = None if sizing.gps_name is None else load("fpv_gps_units", sizing.gps_name, FpvGps)
    return {
        "motor": load("fpv_motors", sizing.motor_name, FpvMotor),
        "propeller": load("fpv_propellers", sizing.propeller_name, FpvPropeller),
        "esc": load("fpv_escs", sizing.esc_name, FpvEsc),
        "pack": load("fpv_packs", sizing.pack_name, FpvPack),
        "flight_controller": load("fpv_flight_controllers", sizing.flight_controller_name, FpvFlightController),
        "gps": gps,
        "receiver": load("fpv_receivers", sizing.receiver_name, FpvReceiver),
        "camera": load("fpv_cameras", sizing.camera_name, FpvCamera),
        "vtx": load("fpv_vtxs", sizing.vtx_name, FpvVtx),
        "antenna": load("fpv_antennas", sizing.antenna_name, FpvAntenna),
        "frame": load("fpv_frames", sizing.frame_stand_in_name, CommercialFrame),
        "goggles": lightest_goggles(db_path, prices),
    }


def price_notes(parts: tuple[FpvPart, ...]) -> tuple[str, ...]:
    """How many parts the price list prices, and a "not counted" line for each one it does not."""
    unpriced = [p for p in parts if p.reference_price_usd in UNPRICED_MARKERS]
    count: str = PRICE_COUNT_NOTE.format(priced=len(parts) - len(unpriced), total=len(parts))
    return (count, *(f"{NOT_COUNTED}: {p.name} price ({p.reference_price_usd or PRICE_NOT_FOUND})"
                     for p in unpriced))


def _notes(sizing: FpvSizingOutput, bom: FpvBOM) -> tuple[str, ...]:
    goggles: str = NO_GOGGLES_NOTE if bom.goggles is None else GOGGLES_NOTE.format(name=bom.goggles.name)
    unpowered = (f"{NOT_COUNTED}: {name} power draw (unpublished; left out of hotel power, never estimated)"
                 for name in sizing.unpowered)
    quantities: str = QUANTITY_NOTE.format(rotors=bom.motor_count, motor=bom.motor.name, propeller=bom.propeller.name)
    return (FRAME_NOTE.format(name=bom.frame.name), goggles, quantities,
            *(f"{NOT_COUNTED}: {item}" for item in sizing.left_out), *unpowered, *price_notes(bom.parts_to_buy))


def select_fpv_bom(db_path: Path, sizing: FpvSizingOutput) -> FpvBOM:
    """The parts list for `sizing`: each part by name from the catalogue at `db_path` (ComponentNotFoundError for
    an unknown name), the lightest goggles as ground kit, and the not-counted lines. The live price list is read
    once for the whole parts list."""
    bom = FpvBOM.model_validate(_parts(db_path, sizing, catalogue_price_list()))
    return bom.model_copy(update={"notes": _notes(sizing, bom)})
