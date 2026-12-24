"""The as-built ledger: every kit mass item, the landing gear and the wiring, each booked under exactly one sizing
breakdown key (kit-fix spec 5.2; keys `built_mass.BUILT_KEYS`). An item the table does not cover raises
`UnmappedLedgerItem`, so a new kit part cannot slip past sizing unbooked.

The table (by kind, then part family / tube role / stock, cover or foam kind, then label):
- parts: rib -> wing or tail by its panel prefix (`wing_parts.WING_LABEL_PREFIXES` / `TAIL_LABEL_PREFIXES`), or
  fuselage for a flat pod's thin sheets (FUSELAGE_RIB_PREFIXES: the cover's doublers `CD-`, the hatches' lids
  `LID-` and nut strips `HN-`); former,
  crutch and bulkhead -> fuselage; doubler -> wing (`WR-`/`WL-`, and the wing-bolt nut plates `NP-`, bonded inside the
  root rib) or fuselage (`WM-`); plate -> fuselage, except a plate carried by a surface or a boom, which goes with it:
  the wing servo plates (`WR-`/`WL-`) -> wing, the fin mount `TM-1` and a tail panel's root plate (`HR-RP`) -> tail,
  the lift-motor plates `MP-<n>` -> lift_booms, the boom-end motor plate `MP-B` -> tail_boom; clamp -> lift_booms
  (`BC-`), except the V-tail root block `VR-1` -> tail and the boom-end motor clamp `MC-B` -> tail_boom (with its
  plate).
- tubes: spar (with its bonded inserts and an EPP root sleeve), socket, pin and the overwrap -> wing; tail_spar ->
  tail; tail_boom -> tail_boom; lift_boom -> lift_booms.
- linear stock: stringer -> fuselage; le and te -> wing or tail by the panel in the label (`LE-WR`, `TE-HL`).
- covers: dbox -> wing; film -> wing (`film_wing`) or tail (`film_<name>` for the tail surfaces sizing names,
  `mass_model.TAIL_SURFACE_NAMES`: htail, vtail, vtail_pair; any other film raises); fuselage -> fuselage.
- foam: panel and control_surface -> wing or tail by the panel in the label (`FP-WR1`, `FC-VL1`); nose_block and
  belly_pad -> foam_blocks.
- strap -> fuselage (a flat pod's battery strap, `slider_mounts`).
- glue -> glue_hardware (K9: adhesive only, `FABRICATION_GLUE_DESCRIPTION`); gear -> landing_gear; wiring -> wiring.
"""

import math
import re
from typing import Callable, Final, Iterable, Literal, Optional

from src.schemas.fabrication import FabricationSettings
from src.tools.fabrication.boom_parts import CLAMP_LABELS, ROOT_BLOCK_LABEL
from src.tools.fabrication.fittings import BOOM_MOTOR_CLAMP_LABEL, BOOM_MOTOR_PLATE_LABEL
from src.tools.fabrication.kit import Kit
from src.tools.fabrication.kit_mass import GEAR_NAME, KitMassEntry, kit_mass_entries
from src.tools.fabrication.pin_station import PLATE_LABEL_PREFIX
from src.tools.fabrication.tail_parts import TAIL_MOUNT_LABEL
from src.tools.fabrication.wing_parts import TAIL_LABEL_PREFIXES, WING_LABEL_PREFIXES
from src.tools.fabrication.wing_retention import NUT_PLATE_LABELS
from src.tools.sizing.built_mass import BUILT_KEYS
from src.tools.sizing.mass_model import TAIL_SURFACE_NAMES

LedgerKind = Literal["part", "tube", "linear", "cover", "foam", "overwrap", "strap", "glue", "gear", "wiring"]
Resolver = Callable[[str, str], Optional[str]]
WIRING_NAME: Final[str] = "wiring"
NUT_PLATE_LABEL_SET: Final[frozenset[str]] = frozenset(NUT_PLATE_LABELS.values())
LIFT_MOTOR_PLATE: Final[re.Pattern[str]] = re.compile(r"^MP-\d+$")  # `boom_parts._motor_plates`: MP-1 .. MP-4
LIFT_CLAMP_LABEL_SET: Final[frozenset[str]] = frozenset(CLAMP_LABELS)
TAIL_BOOM_FITTINGS: Final[frozenset[str]] = frozenset({BOOM_MOTOR_PLATE_LABEL, BOOM_MOTOR_CLAMP_LABEL})
FUSELAGE_FAMILIES: Final[frozenset[str]] = frozenset({"former", "crutch", "bulkhead"})
FUSELAGE_RIB_PREFIXES: Final[tuple[str, ...]] = ("CD-", "LID-", "HN-")  # `cover_doublers`, `hatch`
WING_FILM_LABEL: Final[str] = "film_wing"  # `build_kit`: "film_wing", then "film_<tail surface name>" per tail
TAIL_FILM_LABELS: Final[frozenset[str]] = frozenset(f"film_{name}" for name in TAIL_SURFACE_NAMES)
TUBE_KEYS: Final[dict[str, str]] = {"spar": "wing", "spar_insert": "wing", "spar_sleeve": "wing", "socket": "wing",
                                    "pin": "wing", "overwrap": "wing",
                                    "tail_spar": "tail", "tail_boom": "tail_boom", "lift_boom": "lift_booms"}
STOCK_PREFIXES: Final[dict[str, str]] = {"le": "LE-", "te": "TE-"}
FOAM_SURFACE_PREFIXES: Final[dict[str, str]] = {"panel": "FP-", "control_surface": "FC-"}
FOAM_BLOCK_KINDS: Final[frozenset[str]] = frozenset({"nose_block", "belly_pad"})
COVER_KEYS: Final[dict[str, str]] = {"dbox": "wing", "fuselage": "fuselage"}
FIXED_KEYS: Final[dict[str, str]] = {"strap": "fuselage", "glue": "glue_hardware", "gear": "landing_gear",
                                     "wiring": "wiring"}


class UnmappedLedgerItem(ValueError):
    """An as-built item the mapping table does not cover."""


def _surface_of(label: str) -> Optional[str]:
    """"wing" or "tail" for a label that starts with a wing or tail panel prefix (`WR-04A`, `V-02`), else None."""
    if label.startswith(WING_LABEL_PREFIXES):
        return "wing"
    if label.startswith(TAIL_LABEL_PREFIXES):
        return "tail"
    return None


def _rib(label: str) -> Optional[str]:
    return "fuselage" if label.startswith(FUSELAGE_RIB_PREFIXES) else _surface_of(label)


def _panel_surface(label: str, prefix: str) -> Optional[str]:
    """The surface of a stock or foam label naming its panel after `prefix` (`LE-WR`, `FP-VL1` -> panel `WR`, `VL`)."""
    if not label.startswith(prefix):
        return None
    return _surface_of(label[len(prefix):].rstrip("0123456789") + "-")


def _plate(label: str) -> str:
    if LIFT_MOTOR_PLATE.match(label):
        return "lift_booms"
    if label in TAIL_BOOM_FITTINGS:
        return "tail_boom"
    if label == TAIL_MOUNT_LABEL:
        return "tail"
    return _surface_of(label) or "fuselage"


def _doubler(label: str) -> Optional[str]:
    if label.startswith(WING_LABEL_PREFIXES) or label in NUT_PLATE_LABEL_SET:
        return "wing"
    return "fuselage" if label.startswith(PLATE_LABEL_PREFIX) else None


def _clamp(label: str) -> Optional[str]:
    if label in LIFT_CLAMP_LABEL_SET:
        return "lift_booms"
    if label == ROOT_BLOCK_LABEL:
        return "tail"
    return "tail_boom" if label in TAIL_BOOM_FITTINGS else None


PART_RESOLVERS: Final[dict[str, Callable[[str], Optional[str]]]] = {
    "rib": _rib, "plate": _plate, "doubler": _doubler, "clamp": _clamp}


def _part(family: str, label: str) -> Optional[str]:
    if family in FUSELAGE_FAMILIES:
        return "fuselage"
    resolve = PART_RESOLVERS.get(family)
    return None if resolve is None else resolve(label)


def _tube(role: str, _label: str) -> Optional[str]:
    return TUBE_KEYS.get(role)


def _linear(kind: str, label: str) -> Optional[str]:
    if kind == "stringer":
        return "fuselage"
    prefix = STOCK_PREFIXES.get(kind)
    return None if prefix is None else _panel_surface(label, prefix)


def _cover(kind: str, label: str) -> Optional[str]:
    if kind != "film":
        return COVER_KEYS.get(kind)
    if label == WING_FILM_LABEL:
        return "wing"
    return "tail" if label in TAIL_FILM_LABELS else None


def _foam(kind: str, label: str) -> Optional[str]:
    if kind in FOAM_BLOCK_KINDS:
        return "foam_blocks"
    prefix = FOAM_SURFACE_PREFIXES.get(kind)
    return None if prefix is None else _panel_surface(label, prefix)


RESOLVERS: Final[dict[str, Resolver]] = {"part": _part, "tube": _tube, "overwrap": _tube, "linear": _linear,
                                         "cover": _cover, "foam": _foam}


def sizing_key(kind: LedgerKind, family_or_role: str, label: str) -> str:
    """The one sizing breakdown key an as-built item is booked under (module docstring); `UnmappedLedgerItem` for any
    item off the table."""
    resolve = RESOLVERS.get(kind)
    key = FIXED_KEYS.get(kind) if resolve is None else resolve(family_or_role, label)
    if key is None:
        raise UnmappedLedgerItem(f"as-built item {label!r} ({kind}, {family_or_role}) maps to no sizing key")
    return key


def _checked_mass(name: str, mass_kg: float) -> float:
    if not (math.isfinite(mass_kg) and mass_kg >= 0.0):
        raise ValueError(f"as-built ledger: {name} must be finite and non-negative, got {mass_kg!r}")
    return mass_kg


def kit_ledger(kit: Kit, gear_kg: float, wiring_kg: float, settings: FabricationSettings) -> dict[str, float]:
    """The kit's mass items (`kit_mass_entries`, so it sums to `kit_mass_kg`) plus `gear_kg` and `wiring_kg`, summed
    per sizing key, in `BUILT_KEYS` order."""
    return ledger_from_entries(kit_mass_entries(kit, settings), gear_kg, wiring_kg)


def ledger_from_entries(entries: Iterable[KitMassEntry], gear_kg: float, wiring_kg: float) -> dict[str, float]:
    """`kit_ledger` from kit mass entries already built (the CAD packer's final items, plan Task 15)."""
    gear, wiring = _checked_mass(GEAR_NAME, gear_kg), _checked_mass(WIRING_NAME, wiring_kg)
    booked = [(sizing_key(e.kind, e.family_or_role, e.item.name), e.item.mass_kg) for e in entries]
    booked += [(sizing_key("gear", GEAR_NAME, GEAR_NAME), gear), (sizing_key("wiring", WIRING_NAME, WIRING_NAME), wiring)]
    keys = {key for key, _ in booked}
    return {key: math.fsum(m for k, m in booked if k == key) for key in BUILT_KEYS if key in keys}


__all__ = ["LedgerKind", "UnmappedLedgerItem", "kit_ledger", "ledger_from_entries", "sizing_key"]
