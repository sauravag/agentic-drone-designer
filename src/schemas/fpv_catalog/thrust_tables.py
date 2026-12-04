"""Maker static thrust tables for FPV motor and propeller pairs (Task 6); every row is recorded in
`docs/research/2026-12-03-fpv-propulsion.md`.

Each row carries the maker's test voltage, throttle, thrust and current (ruling PF-11: the 15 % gate then checks power
V x I as well as thrust). Rows are copied from the maker's own load-test tables:
- EMAX E3 1507 product page, "HQ4*4.3 (3-blade propeller)" tables. EMAX's last row is labelled "Max" rather than a
  percentage, so only the 40 / 60 / 80 % rows are taken (no throttle is read into "Max").
- Hobbywing XRotor 2807 technical-parameter PDFs (linked from the product page), "HQ7x3.5x3" and "HQ7x4x3" tables at
  40-100 % throttle.
The maker names the propeller by geometry (e.g. "HQ7x3.5x3"); each row names the catalogued HQProp part of that
geometry, and the research doc notes where HQProp sells more than one variant of it.
"""

from typing import Final

from src.schemas.fpv_catalog.sourcing import quoted_source
from src.schemas.fpv_references import ThrustTableRow

ROW_FIGURES: Final[tuple[str, ...]] = ("voltage_v", "throttle", "thrust_g", "current_a")
PERCENT: Final[float] = 100.0

EMAX_E3_1507_URL: Final[str] = "https://shop.emaxmodel.com/products/emax-e3-1507-brushless-motor"
HOBBYWING_2807_PDF: Final[dict[int, str]] = {
    1300: "https://hobbywing.com/en/uploads/file/20251117/fd94f27f8842dd667fec8a668940d7b2.pdf",
    1500: "https://hobbywing.com/en/uploads/file/20251117/5a28abc3f6f28d186a75261dfa3f21a3.pdf",
    1700: "https://hobbywing.com/en/uploads/file/20251117/986a3b74ff9f5f971bb8a84ba58f4777.pdf",
}
HQ_4X43X3: Final[str] = "HQProp 4X4.3X3V1S"
HQ_7X35X3: Final[str] = "HQProp 7X3.5X3V1S"
HQ_7X4X3: Final[str] = "HQProp 7X4X3"

# (throttle %, thrust g, current A) as printed in the maker's table.
TablePoints = tuple[tuple[float, float, float], ...]


def _table(motor: str, propeller: str, voltage_v: float, url: str, label: str, points: TablePoints) -> tuple[
        ThrustTableRow, ...]:
    """One maker table: a row per throttle point, each quoting its printed line."""
    return tuple(
        ThrustTableRow(
            motor_name=motor, propeller_name=propeller, voltage_v=voltage_v, throttle=pct / PERCENT,
            thrust_g=thrust_g, current_a=current_a,
            sources=(quoted_source(url, ROW_FIGURES,
                                   f"{label}: Voltage {voltage_v:g} V | Throttle {pct:g}% | Thrust {thrust_g:g} g | "
                                   f"Current {current_a:g} A"),))
        for pct, thrust_g, current_a in points)


def _emax_1507(kv: int, voltage_v: float, points: TablePoints) -> tuple[ThrustTableRow, ...]:
    label = f"EMAX E3 1507 Brushless Motor {kv}KV — HQ4*4.3 (3-blade propeller) · 4 test points"
    return _table(f"EMAX E3 1507 {kv}KV", HQ_4X43X3, voltage_v, EMAX_E3_1507_URL, label, points)


def _hobbywing_2807(kv: int, voltage_v: float, prop_label: str, propeller: str,
                    points: TablePoints) -> tuple[ThrustTableRow, ...]:
    label = f"XRotor-2807 {kv}KV Load Performance, {prop_label} Propeller"
    return _table(f"Hobbywing XRotor 2807 {kv}KV", propeller, voltage_v, HOBBYWING_2807_PDF[kv], label, points)


FPV_THRUST_TABLES: Final[tuple[ThrustTableRow, ...]] = (
    *_emax_1507(2700, 24.0, ((40, 284, 3.56), (60, 499, 7.72), (80, 734, 14.2))),
    *_emax_1507(3600, 16.0, ((40, 232, 4.25), (60, 392, 8.54), (80, 569, 15.15))),
    *_hobbywing_2807(1300, 24.0, "HQ7x3.5x3", HQ_7X35X3, (
        (40, 596, 5.3), (50, 913, 9.0), (60, 1258, 13.8), (70, 1635, 20.3), (80, 2053, 28.6), (90, 2482, 38.7),
        (100, 2824, 48.5))),
    *_hobbywing_2807(1300, 24.0, "HQ7x4x3", HQ_7X4X3, (
        (40, 648, 6.4), (50, 966, 10.7), (60, 1326, 16.6), (70, 1732, 24.6), (80, 2162, 34.4), (90, 2560, 46.1),
        (100, 2818, 56.7))),
    *_hobbywing_2807(1500, 20.0, "HQ7x3.5x3", HQ_7X35X3, (
        (40, 535, 5.5), (50, 808, 9.3), (60, 1119, 14.5), (70, 1471, 21.2), (80, 1863, 29.9), (90, 2266, 40.3),
        (100, 2607, 50.7))),
    *_hobbywing_2807(1500, 20.0, "HQ7x4x3", HQ_7X4X3, (
        (40, 605, 6.5), (50, 895, 11.1), (60, 1227, 17.4), (70, 1600, 25.6), (80, 1995, 35.9), (90, 2366, 48.2),
        (100, 2646, 59.5))),
    *_hobbywing_2807(1700, 16.0, "HQ7x3.5x3", HQ_7X35X3, (
        (40, 404, 4.9), (50, 628, 8.6), (60, 885, 13.3), (70, 1173, 19.2), (80, 1491, 27.0), (90, 1825, 36.5),
        (100, 2129, 45.6))),
    *_hobbywing_2807(1700, 16.0, "HQ7x4x3", HQ_7X4X3, (
        (40, 453, 5.8), (50, 695, 10.2), (60, 959, 15.8), (70, 1253, 22.9), (80, 1586, 32.1), (90, 1934, 43.5),
        (100, 2205, 53.9))),
)
