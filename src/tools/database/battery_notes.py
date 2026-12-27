"""What a design's report tells the user about its battery (Task 13j): notes, never sizing inputs. A cell from a draft
or tentative sheet says so; every design gives the capacity the datasheets lose in the cold, as flight time; a class
that is only used when asked for says no independent test of it was found. No temperature input exists."""

from typing import Final

from src.schemas.components import Cell
from src.tools.database.seed_data import catalog_rows

MINUTES_PER_S: Final[float] = 1.0 / 60.0
# (temperature, capacity kept) by cell class, from the datasheets (pack-overhead.md, question 4).
COLD_CAPACITY: Final[dict[str, tuple[tuple[str, float], ...]]] = {
    "energy": (("0 °C", 0.90), ("-10 °C", 0.70)),
    "power": (("0 °C", 0.90), ("-20 °C", 0.85)),
}
COLD_BASIS: Final[str] = (
    "datasheets: Molicel P45B keeps 92 % of its 23 °C capacity at 0 °C (energy falls a little more, so about 90 %) and "
    "86 % at -20 °C at 1C (about 85 %); Samsung 50E keeps 70 % at -10 °C at 1C (an energy cell). Flight time is taken "
    "in proportion to capacity, the reserve kept as it is")
NO_COLD_DATA: Final[str] = (
    "Cold: no cold-temperature data for these packs was read (the makers' curves are images; Tattu's \"96 % at -20 "
    "°C\" for its 350 Wh/kg pack is a claim without a method), so the flight time in the cold is not estimated.")
ASKED_ONLY_CHEMISTRIES: Final[dict[str, str]] = {"lipo_hv": "high-voltage LiPo", "semi_solid": "semi-solid-state"}


def _cell(name: str) -> Cell:
    found = next((c for c in catalog_rows("cells") if c.name == name), None)
    if found is None:
        raise ValueError(f"unknown cell {name!r}")
    return found


def _cold_note(cell: Cell, flight_s: float) -> str:
    kept = COLD_CAPACITY.get(cell.cell_class)
    if kept is None:
        return NO_COLD_DATA
    minutes: float = flight_s * MINUTES_PER_S
    parts = ", ".join(f"at {temp} about {share:.0%} of its capacity, about {minutes * share:.0f} min"
                      for temp, share in kept)
    return (f"Cold: the {cell.name} ({cell.cell_class} cell) holds less in the cold, so the {minutes:.0f} min flight "
            f"shortens: {parts} ({COLD_BASIS}).")


def battery_notes(cell_name: str, flight_s: float) -> tuple[str, ...]:
    """The report's notes on the pack's cell, for a flight of `flight_s` seconds."""
    cell = _cell(cell_name)
    notes: list[str] = []
    if cell.tentative:
        notes.append(f"The {cell.name} is taken from a tentative or draft specification ({cell.source_revision}, "
                     f"{cell.source_date}): its figures may change before the cell is in production; it is used only "
                     "because the cells with a tentative sheet or unconfirmed availability were allowed.")
    if cell.availability != "confirmed":
        notes.append(f"The {cell.name}'s availability to a small builder is unconfirmed ({cell.availability_source}); "
                     "it is used only because the cells with a tentative sheet or unconfirmed availability were "
                     "allowed.")
    if cell.rule_stand_ins:
        notes.append(f"The {cell.name} is a {cell.rule_stand_ins}.")
    if cell.chemistry in ASKED_ONLY_CHEMISTRIES:
        notes.append(f"{ASKED_ONLY_CHEMISTRIES[cell.chemistry].capitalize()} was asked for: its figures are the "
                     "maker's own pack data, and no independent test of the class was found.")
    notes.append(_cold_note(cell, flight_s))
    return tuple(notes)
