"""Regulated rails for the bus-fed loads (final review I1, ruling F-1, amends T5-5).

A datalink, companion computer or payload is fed straight from its source (the distribution node, the power module or
an HV design's LV avionics bus) only when its sourced input range covers that feed from the end-of-reserve to the
charged voltage. Otherwise - the range excludes the feed, or no source gives the range - it takes a builder-supplied
BEC/DC-DC ("<part>_regulator", mounted at its source) whose output sits inside the range: the highest standard rail
that fits, else the middle of the range; with no range, UNKNOWN_RANGE_RAIL_V as the wiring's estimate and a label
telling the builder to set the part's rated input. The regulator's mass is a named estimate booked on its input run
(`Load.device_kg`), so sizing's estimate and the routed wiring both carry it through the shared run set.
"""

from dataclasses import dataclass
from typing import Final, Optional, Protocol, Sequence

STANDARD_RAILS_V: Final[tuple[float, ...]] = (24.0, 12.0, 5.0)  # common BEC/DC-DC outputs, highest first
UNKNOWN_RANGE_RAIL_V: Final[float] = 12.0  # wiring estimate only: the builder sets the part's rated input
# Regulator mass: an estimate (no catalogue part; small switching DC-DC class), a board plus a term growing with the
# power it converts.
REGULATOR_BASE_KG: Final[float] = 0.010
REGULATOR_KG_PER_W: Final[float] = 0.0005
REGULATOR_SUFFIX: Final[str] = "_regulator"
RAIL_IN_NOTE: Final[str] = ("regulated rail for {part}: BEC/DC-DC builder-supplied, rated >= {volts:.1f} V in, "
                            "price not found; mounted at the source ({reason})")
RAIL_OUT_NOTE: Final[str] = "regulated {rail:g} V rail (inside the part's {low:g}-{high:g} V input range)"
UNKNOWN_OUT_NOTE: Final[str] = ("regulated rail: the part's input range not found - the builder sets the output to "
                                "its rated input ({rail:g} V is the wiring estimate)")
EXCLUDED_REASON: Final[str] = "the {low:.1f}-{high:.1f} V feed is outside its {min:g}-{max:g} V input range"
UNKNOWN_REASON: Final[str] = "its input range was not found"
MASS_NOTE: Final[str] = "mass includes the regulator (estimate)"
# One report line per rail (the report's avionics notes list the builder-supplied regulators).
RAIL_LINE: Final[str] = ("{part}: builder-supplied regulator (BEC/DC-DC), price not found, {grams:.0f} g (estimate, "
                         "in the wiring mass); {rail}")
G_PER_KG: Final[float] = 1000.0


class _Run(Protocol):
    from_part: str
    to_part: str
    note: str
    device_kg: float


@dataclass(frozen=True)
class SupplyRange:
    """A part's input-voltage range; None where no source gives a limit."""

    min_v: Optional[float] = None
    max_v: Optional[float] = None

    @property
    def is_known(self) -> bool:
        return self.min_v is not None and self.max_v is not None

    def accepts(self, low_v: float, high_v: float) -> bool:
        """True when the whole feed (end-of-reserve `low_v` to charged `high_v`) is inside a known range."""
        if self.min_v is None or self.max_v is None:
            return False
        return self.min_v <= low_v and high_v <= self.max_v


UNKNOWN: Final[SupplyRange] = SupplyRange()


def supply_of(part: object) -> SupplyRange:
    """The range a part's catalogue row carries (`supply_min_v` / `supply_max_v`); UNKNOWN for none."""
    if part is None:
        return UNKNOWN
    return SupplyRange(getattr(part, "supply_min_v", None), getattr(part, "supply_max_v", None))


def rail_voltage(supply: SupplyRange) -> float:
    """The rail's output: the highest standard rail inside the range, else its middle; UNKNOWN_RANGE_RAIL_V without
    a range."""
    if supply.min_v is None or supply.max_v is None:
        return UNKNOWN_RANGE_RAIL_V
    low, high = supply.min_v, supply.max_v
    return next((v for v in STANDARD_RAILS_V if low <= v <= high), (low + high) / 2.0)


def regulator_mass_kg(watts: float) -> float:
    """The regulator's mass estimate for the power it converts."""
    return REGULATOR_BASE_KG + REGULATOR_KG_PER_W * max(watts, 0.0)


def regulator_name(part: str) -> str:
    return f"{part}{REGULATOR_SUFFIX}"


def is_regulator(part: str) -> bool:
    return part.endswith(REGULATOR_SUFFIX)


def reason(supply: SupplyRange, low_v: float, high_v: float) -> str:
    """Why the part needs a rail (the input run's note)."""
    if not supply.is_known:
        return UNKNOWN_REASON
    return EXCLUDED_REASON.format(low=low_v, high=high_v, min=supply.min_v, max=supply.max_v)


def out_note(supply: SupplyRange, rail_v: float) -> str:
    """The rail-to-part run's note."""
    if not supply.is_known:
        return UNKNOWN_OUT_NOTE.format(rail=rail_v)
    return RAIL_OUT_NOTE.format(rail=rail_v, low=supply.min_v, high=supply.max_v)


def rail_summary(runs: Sequence[_Run]) -> tuple[tuple[str, ...], float]:
    """(one line per regulated rail, the regulators' total mass kg) of a run set: each regulator's input run carries
    its mass, its output run the rail it supplies."""
    lines: list[str] = []
    for run in (r for r in runs if is_regulator(r.to_part) and r.device_kg > 0.0):
        part: str = run.to_part[:-len(REGULATOR_SUFFIX)]
        out = next((r for r in runs if r.from_part == run.to_part and r.to_part == part), None)
        rail: str = out.note.split("; ")[0] if out is not None else ""
        lines.append(RAIL_LINE.format(part=part, grams=run.device_kg * G_PER_KG, rail=rail))
    return tuple(lines), sum(r.device_kg for r in runs if is_regulator(r.to_part))
