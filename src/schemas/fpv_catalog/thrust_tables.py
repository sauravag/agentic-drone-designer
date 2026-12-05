"""Maker static thrust tables for FPV motor and propeller pairs (Task 6); every row is recorded in
`docs/research/2026-12-03-fpv-propulsion.md`.

Each row carries the maker's test voltage, throttle, thrust and current (ruling PF-11: the 15 % gate then checks power
V x I as well as thrust). Rows are transcribed from the maker's own load-test tables, and each source's `note` holds
the maker's printed line as literal text, typed separately from the figures (review I2), so a transcription slip
shows as a mismatch between the two:
- EMAX E3 1507 product page, "HQ4*4.3 (3-blade propeller)" tables. EMAX's last row is labelled "Max" rather than a
  percentage, so only the 40 / 60 / 80 % rows are taken (no throttle is read into "Max").
- Hobbywing XRotor 2807 technical-parameter PDFs (linked from the product page), "HQ7x3.5x3" and "HQ7x4x3" tables at
  40-100 % throttle.
The maker names the propeller by geometry (e.g. "HQ7x3.5x3"); each row names the catalogued HQProp part of that
geometry (ruling FR-16).
"""

from typing import Final

from src.schemas.fpv_catalog.sourcing import quoted_source
from src.schemas.fpv_references import ThrustTableRow

ROW_FIGURES: Final[tuple[str, ...]] = ("voltage_v", "throttle", "thrust_g", "current_a", "rpm")
PERCENT: Final[float] = 100.0

EMAX_E3_1507_URL: Final[str] = "https://shop.emaxmodel.com/products/emax-e3-1507-brushless-motor"
HOBBYWING_2807_PDF: Final[dict[int, str]] = {
    1300: "https://hobbywing.com/en/uploads/file/20251117/fd94f27f8842dd667fec8a668940d7b2.pdf",
    1500: "https://hobbywing.com/en/uploads/file/20251117/5a28abc3f6f28d186a75261dfa3f21a3.pdf",
    1700: "https://hobbywing.com/en/uploads/file/20251117/986a3b74ff9f5f971bb8a84ba58f4777.pdf",
}
EMAX_COLUMNS: Final[str] = ("columns Voltage V | Current A | Thrust g | Power W | Efficiency g/W | Speed RPM | "
                            "Throttle %")
HOBBYWING_COLUMNS: Final[str] = ("columns Throttle（%) | Thrust(g) | Current(A) | Power(W) | Speed(RPM) | "
                                 "Efficiency(g/W)")
HQ_4X43X3: Final[str] = "HQProp 4X4.3X3V1S"
HQ_7X35X3: Final[str] = "HQProp 7X3.5X3V1S"
HQ_7X4X3: Final[str] = "HQProp 7X4X3"

# Separates a note's table label from the maker's printed line; the line is everything after its first occurrence, so
# apostrophes or quotes in either part never matter.
MAKER_LINE_MARKER: Final[str] = " | maker line: "

# (throttle %, thrust g, current A, speed rpm, the maker's printed line as literal text). The rpm is the maker's
# "Speed RPM" / "Speed(RPM)" column of the same printed line (ruling FR-27).
TablePoints = tuple[tuple[float, float, float, float, str], ...]


def _table(motor: str, propeller: str, voltage_v: float, url: str, context: str, points: TablePoints) -> tuple[
        ThrustTableRow, ...]:
    """One maker table: a row per throttle point; the note is the literal printed line under its table's label."""
    return tuple(
        ThrustTableRow(motor_name=motor, propeller_name=propeller, voltage_v=voltage_v, throttle=pct / PERCENT,
                       thrust_g=thrust_g, current_a=current_a, rpm=rpm,
                       sources=(quoted_source(url, ROW_FIGURES,
                                              f"transcribed from {context}{MAKER_LINE_MARKER}{line}"),))
        for pct, thrust_g, current_a, rpm, line in points)


def maker_line(note: str) -> str:
    """The maker's printed line held in a thrust-row note (ValueError if the note has no maker line)."""
    _, marker, line = note.partition(MAKER_LINE_MARKER)
    if not marker:
        raise ValueError(f"thrust-row note has no maker line: {note!r}")
    return line


EMAX_1507_2700_CONTEXT: Final[str] = ("the EMAX E3 1507 page table 'EMAX E3 1507 Brushless Motor 2700KV — HQ4*4.3 "
                                      f"(3-blade propeller) · 4 test points', {EMAX_COLUMNS}")
EMAX_1507_3600_CONTEXT: Final[str] = ("the EMAX E3 1507 page table 'EMAX E3 1507 Brushless Motor 3600KV — HQ4*4.3 "
                                      f"(3-blade propeller) · 4 test points', {EMAX_COLUMNS}")


def _hobbywing_context(kv: int, voltage_label: str, prop_label: str) -> str:
    return (f"the Hobbywing 'XRotor-2807 {kv}KV Specification' PDF, Load Performance table '{voltage_label} "
            f"{prop_label} Propeller', {HOBBYWING_COLUMNS}")


FPV_THRUST_TABLES: Final[tuple[ThrustTableRow, ...]] = (
    *_table("EMAX E3 1507 2700KV", HQ_4X43X3, 24.0, EMAX_E3_1507_URL, EMAX_1507_2700_CONTEXT, (
        (40, 284, 3.56, 20758, "24 | 3.56 | 284 | 85.44 | 3.32 | 20758 | 40"),
        (60, 499, 7.72, 27547, "24 | 7.72 | 499 | 185.28 | 2.69 | 27547 | 60"),
        (80, 734, 14.2, 33436, "24 | 14.2 | 734 | 340.8 | 2.15 | 33436 | 80"))),
    *_table("EMAX E3 1507 3600KV", HQ_4X43X3, 16.0, EMAX_E3_1507_URL, EMAX_1507_3600_CONTEXT, (
        (40, 232, 4.25, 18904, "16 | 4.25 | 232 | 68 | 3.41 | 18904 | 40"),
        (60, 392, 8.54, 24468, "16 | 8.54 | 392 | 136.64 | 2.87 | 24468 | 60"),
        (80, 569, 15.15, 29459, "16 | 15.15 | 569 | 242.4 | 2.35 | 29459 | 80"))),
    *_table("Hobbywing XRotor 2807 1300KV", HQ_7X35X3, 24.0, HOBBYWING_2807_PDF[1300],
            _hobbywing_context(1300, "24V (6S LIPO)", "HQ7x3.5x3"), (
                (40, 596, 5.3, 10925, "40% 596 5.3 128 10925 4.66"),
                (50, 913, 9.0, 13198, "50% 913 9.0 215 13198 4.24"),
                (60, 1258, 13.8, 15318, "60% 1258 13.8 332 15318 3.79"),
                (70, 1635, 20.3, 17419, "70% 1635 20.3 487 17419 3.36"),
                (80, 2053, 28.6, 19433, "80% 2053 28.6 688 19433 2.98"),
                (90, 2482, 38.7, 21096, "90% 2482 38.7 930 21096 2.67"),
                (100, 2824, 48.5, 22329, "100% 2824 48.5 1165 22329 2.43"))),
    *_table("Hobbywing XRotor 2807 1300KV", HQ_7X4X3, 24.0, HOBBYWING_2807_PDF[1300],
            _hobbywing_context(1300, "24V (6S LIPO)", "HQ7x4x3"), (
                (40, 648, 6.4, 10608, "40% 648 6.4 155 10608 4.19"),
                (50, 966, 10.7, 12747, "50% 966 10.7 257 12747 3.76"),
                (60, 1326, 16.6, 14736, "60% 1326 16.6 400 14736 3.31"),
                (70, 1732, 24.6, 16623, "70% 1732 24.6 591 16623 2.93"),
                (80, 2162, 34.4, 18358, "80% 2162 34.4 827 18358 2.61"),
                (90, 2560, 46.1, 19775, "90% 2560 46.1 1107 19775 2.31"),
                (100, 2818, 56.7, 20611, "100% 2818 56.7 1361 20611 2.07"))),
    *_table("Hobbywing XRotor 2807 1500KV", HQ_7X35X3, 20.0, HOBBYWING_2807_PDF[1500],
            _hobbywing_context(1500, "20V (5S LIPO)", "HQ7x3.5x3"), (
                (40, 535, 5.5, 10429, "40% 535 5.5 110 10429 4.86"),
                (50, 808, 9.3, 12590, "50% 808 9.3 188 12590 4.30"),
                (60, 1119, 14.5, 14650, "60% 1119 14.5 292 14650 3.83"),
                (70, 1471, 21.2, 16672, "70% 1471 21.2 427 16672 3.44"),
                (80, 1863, 29.9, 18599, "80% 1863 29.9 601 18599 3.10"),
                (90, 2266, 40.3, 20250, "90% 2266 40.3 810 20250 2.80"),
                (100, 2607, 50.7, 21513, "100% 2607 50.7 1019 21513 2.56"))),
    *_table("Hobbywing XRotor 2807 1500KV", HQ_7X4X3, 20.0, HOBBYWING_2807_PDF[1500],
            _hobbywing_context(1500, "20V (5S LIPO)", "HQ7x4x3"), (
                (40, 605, 6.5, 10200, "40% 605 6.5 130 10200 4.65"),
                (50, 895, 11.1, 12233, "50% 895 11.1 224 12233 4.00"),
                (60, 1227, 17.4, 14120, "60% 1227 17.4 351 14120 3.50"),
                (70, 1600, 25.6, 15929, "70% 1600 25.6 515 15929 3.11"),
                (80, 1995, 35.9, 17646, "80% 1995 35.9 722 17646 2.76"),
                (90, 2366, 48.2, 19087, "90% 2366 48.2 967 19087 2.45"),
                (100, 2646, 59.5, 19984, "100% 2646 59.5 1195 19984 2.22"))),
    *_table("Hobbywing XRotor 2807 1700KV", HQ_7X35X3, 16.0, HOBBYWING_2807_PDF[1700],
            _hobbywing_context(1700, "16V (4S LIPO)", "HQ7x3.5x3"), (
                (40, 404, 4.9, 9342, "40% 404 4.9 79 9342 5.10"), (50, 628, 8.6, 11353, "50% 628 8.6 137 11353 4.57"),
                (60, 885, 13.3, 13211, "60% 885 13.3 213 13211 4.16"),
                (70, 1173, 19.2, 15015, "70% 1173 19.2 309 15015 3.80"),
                (80, 1491, 27.0, 16799, "80% 1491 27.0 432 16799 3.45"),
                (90, 1825, 36.5, 18397, "90% 1825 36.5 585 18397 3.12"),
                (100, 2129, 45.6, 19601, "100% 2129 45.6 731 19601 2.91"))),
    *_table("Hobbywing XRotor 2807 1700KV", HQ_7X4X3, 16.0, HOBBYWING_2807_PDF[1700],
            _hobbywing_context(1700, "16V (4S LIPO)", "HQ7x4x3"), (
                (40, 453, 5.8, 9085, "40% 453 5.8 92 9085 4.91"), (50, 695, 10.2, 11030, "50% 695 10.2 163 11030 4.26"),
                (60, 959, 15.8, 12742, "60% 959 15.8 253 12742 3.78"),
                (70, 1253, 22.9, 14381, "70% 1253 22.9 367 14381 3.41"),
                (80, 1586, 32.1, 16007, "80% 1586 32.1 514 16007 3.08"),
                (90, 1934, 43.5, 17463, "90% 1934 43.5 697 17463 2.78"),
                (100, 2205, 53.9, 18503, "100% 2205 53.9 864 18503 2.55"))),
)
