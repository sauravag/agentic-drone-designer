"""Researched FPV motors (Task 6); every row and gap is recorded in `docs/research/2026-12-03-fpv-propulsion.md`.

A motor is admitted only with a published KV, internal resistance, no-load current, maximum current, mass and rated
cells (the drive model needs all six); a motor missing one is left out and listed in the research doc, never
estimated. Each source's `note` quotes the page text behind its figures.

Field rules (also stated in the research doc):
- `prop_sizes_in`: the size classes (SIZE_CLASS_HALF_WIDTH_IN: diameter rounded half-up) of every whole inch in the
  maker's recommended propeller range and of each stated end, so "5–5.5 in" gives (5, 6). Where the maker names
  propellers instead of a range, the classes of the named propellers.
- `max_current_a`: the maker's peak or maximum current as published (EMAX "Peak current", Hobbywing "Maximum
  Current", a short-duration rating: "/6s" is six seconds).
- `i0_a`: the published idle / no-load current at the voltage the maker states (EMAX at 10 V, Hobbywing at the
  stated pack voltage); the voltage stays in the quote.
- `shaft_diameter_mm`: the diameter of the shaft the propeller mounts on (EMAX "Propeller shaft ... M5", Hobbywing
  "D5+M5" / "Φ5mm+M5"), which is what a propeller hub must fit.
- `mass_kg`: as published. EMAX 2207 and 2807 weights exclude the silicone leads (the page says so); the 1407 and
  1507 weights include wire; Hobbywing gives "Motor Weight" (2207.5: "With wire").
"""

from typing import Final, Optional

from src.schemas.fpv_catalog.sourcing import MILLIOHM_TO_OHM, quoted_source
from src.schemas.fpv_components import FpvMotor
from src.units import G_TO_KG

ELECTRICAL_FIGURES: Final[tuple[str, ...]] = (
    "kv", "cells_min", "cells_max", "prop_sizes_in", "mass_kg", "i0_a", "rm_ohm", "max_current_a", "max_power_w")
PLATFORM_FIGURES: Final[tuple[str, ...]] = ("stator", "shaft_diameter_mm", "mount_pattern")
HOBBYWING_FIGURES: Final[tuple[str, ...]] = ELECTRICAL_FIGURES + PLATFORM_FIGURES
EMAX: Final[str] = "EMAX"
HOBBYWING: Final[str] = "Hobbywing"
PROP_SHAFT_M5_MM: Final[float] = 5.0  # an M5 propeller shaft (EMAX "M5", Hobbywing "D5+M5" / "Φ5mm+M5")

EMAX_E3_1407_URL: Final[str] = "https://shop.emaxmodel.com/products/emax-e3-1407"
EMAX_E3_1507_URL: Final[str] = "https://shop.emaxmodel.com/products/emax-e3-1507-brushless-motor"
EMAX_E3_2207_URL: Final[str] = (
    "https://shop.emaxmodel.com/products/"
    "eamx-ecoiii-series-2207-3-6s-1700kv-1900kv-2400kv-brushless-motor-drone-motor-accessories")
EMAX_E3_2807_URL: Final[str] = (
    "https://shop.emaxmodel.com/products/"
    "eamx-ecoiii-series-2807-3-6s-1300kv-1500kv-1700kv-brushless-motor-drone-motor-accessories")
EMAX_ECOII_2807_URL: Final[str] = (
    "https://shop.emaxmodel.com/products/"
    "emax-eco-ii-series-2807-1300kv-1700kv-1500kv-brushless-motor-for-rc-drone-fpv-racing")
HOBBYWING_2807_URL: Final[str] = "https://hobbywing.com/en/products/-xrotor2807"
HOBBYWING_22075_URL: Final[str] = "https://hobbywing.com/en/products/xrotor-22075"
HOBBYWING_22075_1980_PDF: Final[str] = (
    "https://hobbywing.com/en/uploads/file/20260312/952e0cf65ecd7818313f5ba375a5b2e3.pdf")
HOBBYWING_22075_1780_PDF: Final[str] = (
    "https://hobbywing.com/en/uploads/file/20251117/feb50ba5342e53ce2431c20799f047d8.pdf")

HOBBYWING_TABLE: Final[str] = ("transcribed from the hobbywing.com specification table "
                               "(rows: values in the column for this KV): ")
EMAX_TABLE_HEADER: Final[str] = ("transcribed from the EMAX page table '05 / Electrical Specifications', columns "
                                 "KV | Cells | Propeller | Weight | Idle current at 10 V | Resistance | Peak current | "
                                 "Maximum power")
EMAX_PLATFORM: Final[str] = "transcribed from the EMAX page (title and 'Platform Details' table): "
E3_1407_PLATFORM: Final[str] = (EMAX_PLATFORM + "EMAX E3 1407 | Propeller shaft | M5 clockwise thread | "
                                "Mounting pattern | 12 × 12 mm, four M2 holes")
E3_1507_PLATFORM: Final[str] = (EMAX_PLATFORM + "EMAX E3 1507 | Propeller shaft | M5 clockwise thread | "
                                "Mounting pattern | 12 × 12mm, four M2 holes")
E3_2207_PLATFORM: Final[str] = (EMAX_PLATFORM + "EMAX E3 2207 | Propeller shaft | M5, clockwise thread | "
                                "Mounting pattern | 16 × 16 mm, four M3 holes")
E3_2807_PLATFORM: Final[str] = (EMAX_PLATFORM + "EMAX E3 2807 | Propeller shaft | M5, clockwise thread | "
                                "Mounting pattern | 19 × 19 mm, four M3 holes")
ECOII_2807_PLATFORM: Final[str] = (EMAX_PLATFORM + "EMAX ECO II 2807 | Propeller shaft | M5, clockwise thread | "
                                   "Mounting pattern | 19 × 19 mm hole pattern")


def _emax(name: str, url: str, platform_quote: str, stator: str, mount: str, *, kv: float, cells: tuple[int, int],
          props: tuple[int, ...], mass_g: float, i0_a: float, rm_mohm: float, max_a: float, max_w: float,
          row_quote: str) -> FpvMotor:
    """An EMAX motor from one row of its page's electrical table plus the page's platform details."""
    return FpvMotor(
        name=name, vendor=EMAX, kv=kv, cells_min=cells[0], cells_max=cells[1], prop_sizes_in=props,
        mass_kg=mass_g * G_TO_KG, i0_a=i0_a, rm_ohm=rm_mohm * MILLIOHM_TO_OHM, max_current_a=max_a,
        max_power_w=max_w, stator=stator, shaft_diameter_mm=PROP_SHAFT_M5_MM, mount_pattern=mount,
        sources=(quoted_source(url, ELECTRICAL_FIGURES, f"{EMAX_TABLE_HEADER} || {row_quote}"),
                 quoted_source(url, PLATFORM_FIGURES, platform_quote)))


def _emax_e3_1507(kv: float, cells: tuple[int, int], i0_a: float, rm_mohm: float, max_a: float, max_w: float,
                  card_quote: str) -> FpvMotor:
    """An E3 1507: its page gives the electrical figures per KV in a card, and one weight for both KVs."""
    return FpvMotor(
        name=f"EMAX E3 1507 {kv:.0f}KV", vendor=EMAX, kv=kv, cells_min=cells[0], cells_max=cells[1],
        prop_sizes_in=(3, 4), mass_kg=16.3 * G_TO_KG, i0_a=i0_a, rm_ohm=rm_mohm * MILLIOHM_TO_OHM,
        max_current_a=max_a, max_power_w=max_w, stator="1507", shaft_diameter_mm=PROP_SHAFT_M5_MM,
        mount_pattern="12 × 12mm, four M2 holes",
        sources=(quoted_source(EMAX_E3_1507_URL, ELECTRICAL_FIGURES,
                               f"transcribed from the EMAX E3 1507 page '04 / Electrical Specifications' card: "
                               f"{card_quote} || "
                               "'03 / Platform Details' Weight | 16.3g with wire"),
                 quoted_source(EMAX_E3_1507_URL, PLATFORM_FIGURES, E3_1507_PLATFORM)))


def _hobbywing(name: str, url: str, *, kv: float, cells: tuple[int, int], props: tuple[int, ...], mass_g: float,
               i0_a: float, rm_mohm: float, max_a: float, max_w: float, stator: str, mount: str,
               quote: str) -> FpvMotor:
    """A Hobbywing XRotor motor from its page's specification table (one column per KV)."""
    return FpvMotor(
        name=name, vendor=HOBBYWING, kv=kv, cells_min=cells[0], cells_max=cells[1], prop_sizes_in=props,
        mass_kg=mass_g * G_TO_KG, i0_a=i0_a, rm_ohm=rm_mohm * MILLIOHM_TO_OHM, max_current_a=max_a,
        max_power_w=max_w, stator=stator, shaft_diameter_mm=PROP_SHAFT_M5_MM, mount_pattern=mount,
        sources=(quoted_source(url, HOBBYWING_FIGURES, quote),))


def _hobbywing_22075(kv: float, i0_a: float, max_a: float, max_w: float, rm_mohm: float, datasheet_url: str,
                     page_quote: str, stator_quote: str) -> FpvMotor:
    """An XRotor 2207.5SL: the page's specification table, plus the stator size from its technical-parameters PDF.
    Both notes are literal text typed separately from the figures (review I2)."""
    page_figures = tuple(f for f in HOBBYWING_FIGURES if f != "stator")
    return FpvMotor(
        name=f"Hobbywing XRotor 2207.5SL {kv:.0f}KV", vendor=HOBBYWING, kv=kv, cells_min=6, cells_max=6,
        prop_sizes_in=(5,), mass_kg=38.0 * G_TO_KG, i0_a=i0_a, rm_ohm=rm_mohm * MILLIOHM_TO_OHM, max_current_a=max_a,
        max_power_w=max_w, stator="Φ22.5*7.6mm", shaft_diameter_mm=PROP_SHAFT_M5_MM, mount_pattern="Φ16mm-4×M3",
        sources=(quoted_source(HOBBYWING_22075_URL, page_figures, page_quote),
                 quoted_source(datasheet_url, ("stator",), stator_quote)))


def _hobbywing_2807(kv: float, cells: tuple[int, int], mass_g: float, i0_a: float, max_a: float, max_w: float,
                    rm_mohm: float, quote: str) -> FpvMotor:
    """An XRotor 2807 from its page's specification table; `quote` is the literal column text (review I2)."""
    return _hobbywing(
        f"Hobbywing XRotor 2807 {kv:.0f}KV", HOBBYWING_2807_URL, kv=kv, cells=cells, props=(7,), mass_g=mass_g,
        i0_a=i0_a, rm_mohm=rm_mohm, max_a=max_a, max_w=max_w, stator="2807", mount="Φ19mm-4xM3", quote=quote)


FPV_MOTORS: Final[tuple[FpvMotor, ...]] = (
    # 3- to 4-inch: EMAX E3 1407 and E3 1507
    _emax("EMAX E3 1407 2800KV", EMAX_E3_1407_URL, E3_1407_PLATFORM, "1407", "12 × 12 mm, four M2 holes",
          kv=2800.0, cells=(4, 4), props=(3, 4), mass_g=15.4, i0_a=0.8, rm_mohm=190.0, max_a=16.5, max_w=264.0,
          row_quote="2800KV | 4S | 3–4 in | 15.4 g | 0.8 A | 190 mΩ | 16.5 A at 4S | 264 W at 4S"),
    _emax("EMAX E3 1407 3300KV", EMAX_E3_1407_URL, E3_1407_PLATFORM, "1407", "12 × 12 mm, four M2 holes",
          kv=3300.0, cells=(3, 4), props=(3, 4), mass_g=15.4, i0_a=0.9, rm_mohm=143.0, max_a=22.5, max_w=360.0,
          row_quote="3300KV | 3–4S | 3–4 in | 15.4 g | 0.9 A | 143 mΩ | 22.5 A at 4S | 360 W at 4S"),
    _emax("EMAX E3 1407 4100KV", EMAX_E3_1407_URL, E3_1407_PLATFORM, "1407", "12 × 12 mm, four M2 holes",
          kv=4100.0, cells=(3, 4), props=(3, 4), mass_g=15.4, i0_a=1.3, rm_mohm=98.0, max_a=25.8, max_w=413.0,
          row_quote="4100KV | 3–4S | 3–4 in | 15.4 g | 1.3 A | 98 mΩ | 25.8 A at 4S | 413 W at 4S"),
    _emax_e3_1507(2700.0, (4, 6), 0.8, 178.0, 23.2, 557.0,
                  "2700KV Battery cells4–6S Recommended prop3–4″ Idle current0.8A @ 10V Resistance178mΩ "
                  "Peak current (spec)23.2A @ 6S Max power (spec)557W @ 6S"),
    _emax_e3_1507(3600.0, (3, 4), 1.1, 126.0, 24.4, 390.0,
                  "3600KV Battery cells3–4S Recommended prop3–4″ Idle current1.1A @ 10V Resistance126mΩ "
                  "Peak current (spec)24.4A @ 4S Max power (spec)390W @ 4S"),
    # 5-inch (5–5.5 in reaches class 6): EMAX E3 2207, Hobbywing XRotor 2207.5SL
    _emax("EMAX E3 2207 1700KV", EMAX_E3_2207_URL, E3_2207_PLATFORM, "2207", "16 × 16 mm, four M3 holes",
          kv=1700.0, cells=(3, 6), props=(5, 6), mass_g=31.9, i0_a=1.2, rm_mohm=74.0, max_a=42.0, max_w=1050.0,
          row_quote="1700KV | 3–6S | 5–5.5 in | 31.9 g | 1.2 A | 74 mΩ | 42 A at 6S | 1,050 W at 6S"),
    _emax("EMAX E3 2207 1900KV", EMAX_E3_2207_URL, E3_2207_PLATFORM, "2207", "16 × 16 mm, four M3 holes",
          kv=1900.0, cells=(3, 6), props=(5,), mass_g=31.6, i0_a=1.5, rm_mohm=64.0, max_a=50.0, max_w=1260.0,
          row_quote="1900KV | 3–6S | 5 in | 31.6 g | 1.5 A | 64 mΩ | 50 A at 6S | 1,260 W at 6S"),
    _emax("EMAX E3 2207 2400KV", EMAX_E3_2207_URL, E3_2207_PLATFORM, "2207", "16 × 16 mm, four M3 holes",
          kv=2400.0, cells=(3, 4), props=(5, 6), mass_g=31.5, i0_a=2.1, rm_mohm=48.0, max_a=45.0, max_w=750.0,
          row_quote="2400KV | 3–4S | 5–5.5 in | 31.5 g | 2.1 A | 48 mΩ | 45 A at 4S | 750 W at 4S"),
    _hobbywing_22075(
        1980.0, 3.2, 49.0, 1166.0, 65.0, HOBBYWING_22075_1980_PDF,
        HOBBYWING_TABLE + "Model XRotor 2207.5SL | 1980KV | LiPo Cells（LiPo） 6S | No-Load Current 3.2A/24V | "
        "Maximum current (Non-hermetic Ambient Temperature ≤ 25℃） 49A/3s | Max Power 1166W/3s | Motor Weight "
        "38g (With wire) | Internal Resistance 65mΩ | Shaft Diameter Φ5mm+M5 | Screw Diameter / Thread "
        "Φ16mm-4×M3 | Propeller 6S LiPo:HQ-5037,HQ J37",
        "transcribed from the XRotor-2207.5SL-1980KV technical-parameters PDF: 定子尺寸 Φ22.5*7.6mm Stator Size"),
    _hobbywing_22075(
        1780.0, 2.7, 41.0, 988.0, 76.0, HOBBYWING_22075_1780_PDF,
        HOBBYWING_TABLE + "Model XRotor 2207.5SL | 1780KV | LiPo Cells（LiPo） 6S | No-Load Current 2.7A/24V | "
        "Maximum current (Non-hermetic Ambient Temperature ≤ 25℃） 41A/3s | Max Power 988W/3s | Motor Weight "
        "38g (With wire) | Internal Resistance 76mΩ | Shaft Diameter Φ5mm+M5 | Screw Diameter / Thread "
        "Φ16mm-4×M3 | Propeller 6S LiPo:GF-51477,GF-F4S",
        "transcribed from the XRotor-2207.5SL-1780KV technical-parameters PDF: 定子尺寸 Φ22.5*7.6mm Stator Size"),
    # 6- to 7-inch: EMAX E3 2807 and ECO II 2807; 7-inch: Hobbywing XRotor 2807
    _emax("EMAX E3 2807 1300KV", EMAX_E3_2807_URL, E3_2807_PLATFORM, "2807", "19 × 19 mm, four M3 holes",
          kv=1300.0, cells=(3, 6), props=(6, 7), mass_g=49.6, i0_a=1.4, rm_mohm=60.0, max_a=55.0, max_w=1390.0,
          row_quote="1300KV | 3–6S | 6–7 in | 49.6 g | 1.4 A | 60 mΩ | 55 A at 6S | 1,390 W at 6S"),
    _emax("EMAX E3 2807 1500KV", EMAX_E3_2807_URL, E3_2807_PLATFORM, "2807", "19 × 19 mm, four M3 holes",
          kv=1500.0, cells=(3, 6), props=(6, 7), mass_g=49.6, i0_a=1.8, rm_mohm=50.0, max_a=63.0, max_w=1590.0,
          row_quote="1500KV | 3–6S | 6–7 in | 49.6 g | 1.8 A | 50 mΩ | 63 A at 6S | 1,590 W at 6S"),
    _emax("EMAX E3 2807 1700KV", EMAX_E3_2807_URL, E3_2807_PLATFORM, "2807", "19 × 19 mm, four M3 holes",
          kv=1700.0, cells=(3, 4), props=(6, 7), mass_g=49.6, i0_a=2.1, rm_mohm=40.0, max_a=54.0, max_w=907.0,
          row_quote="1700KV | 3–4S | 6–7 in | 49.6 g | 2.1 A | 40 mΩ | 54 A at 4S | 907 W at 4S"),
    _emax("EMAX ECO II 2807 1300KV", EMAX_ECOII_2807_URL, ECOII_2807_PLATFORM, "2807", "19 × 19 mm hole pattern",
          kv=1300.0, cells=(3, 6), props=(6, 7), mass_g=47.6, i0_a=1.3, rm_mohm=58.0, max_a=52.0, max_w=1310.0,
          row_quote="1300KV | 3–6S | 6–7 in | 47.6 g | 1.3 A | 58 mΩ | 52 A at 6S | 1,310 W at 6S"),
    _emax("EMAX ECO II 2807 1500KV", EMAX_ECOII_2807_URL, ECOII_2807_PLATFORM, "2807", "19 × 19 mm hole pattern",
          kv=1500.0, cells=(3, 5), props=(6, 7), mass_g=46.9, i0_a=1.6, rm_mohm=49.0, max_a=58.0, max_w=1210.0,
          row_quote="1500KV | 3–5S | 6–7 in | 46.9 g | 1.6 A | 49 mΩ | 58 A at 5S | 1,210 W at 5S"),
    _emax("EMAX ECO II 2807 1700KV", EMAX_ECOII_2807_URL, ECOII_2807_PLATFORM, "2807", "19 × 19 mm hole pattern",
          kv=1700.0, cells=(3, 4), props=(6, 7), mass_g=47.9, i0_a=2.1, rm_mohm=41.0, max_a=52.0, max_w=870.0,
          row_quote="1700KV | 3–4S | 6–7 in | 47.9 g | 2.1 A | 41 mΩ | 52 A at 4S | 870 W at 4S"),
    _hobbywing_2807(
        1300.0, (4, 6), 59.0, 2.0, 56.7, 1361.0, 53.8,
        HOBBYWING_TABLE + "Model XRotor 2807 1300KV | LiPo Cells（LiPo） 4-6S | No-Load Current 2A/24V | "
        "Maximum Current 56.7A/6s"
        " | Maximum Power 1361W/6s | Motor Weight 59g | Internal Resistance 53.8mΩ | Shaft Diameter D5+M5 | "
        "Screw Diameter / Thread Φ19mm-4xM3 | Propeller 4-6S:HQ7x3.5x3; HQ7x4x3"),
    _hobbywing_2807(
        1500.0, (4, 5), 58.7, 2.27, 59.5, 1195.0, 43.6,
        HOBBYWING_TABLE + "Model XRotor 2807 1500KV | LiPo Cells（LiPo） 4-5S | No-Load Current 2.27A/20V | "
        "Maximum Current "
        "59.5A/7s | Maximum Power 1195W/7s | Motor Weight 58.7g | Internal Resistance 43.6mΩ | Shaft Diameter"
        " D5+M5 | Screw Diameter / Thread Φ19mm-4xM3 | Propeller 4-5S:HQ7x3.5x3; HQ7x4x3"),
    _hobbywing_2807(
        1700.0, (3, 4), 58.4, 2.13, 53.9, 864.0, 37.5,
        HOBBYWING_TABLE + "Model XRotor 2807 1700KV | LiPo Cells（LiPo） 3-4S | No-Load Current 2.13A/16V | "
        "Maximum Current "
        "53.9A/13s | Maximum Power 864W/13s | Motor Weight 58.4g | Internal Resistance 37.5mΩ | Shaft "
        "Diameter D5+M5 | Screw Diameter / Thread Φ19mm-4xM3 | Propeller 3-4S:HQ7x3.5x3; HQ7x4x3"),
)

# Motor families whose published mass leaves out, or does not say whether it includes, the motor leads (Task 6 M1).
# The evaluation reports the note as left out; no lead mass is sourced, so none is added (never invented).
MOTOR_MASS_BASIS_NOTES: Final[dict[str, str]] = {
    "EMAX E3 2207": "published motor weight excludes the silicone leads; lead mass not modelled",
    "EMAX E3 2807": "published motor weight excludes the silicone leads; lead mass not modelled",
    "Hobbywing XRotor 2807": "published 'Motor Weight' (59 g / 58.7 g / 58.4 g by KV) does not state whether the "
                             "leads are included; lead mass not modelled",
}


def motor_mass_basis_note(motor_name: str) -> Optional[str]:
    """The mass-basis note for a catalogued motor's family, or None when its published mass includes the leads."""
    return next((note for family, note in MOTOR_MASS_BASIS_NOTES.items() if motor_name.startswith(f"{family} ")),
                None)


# (role, prop size in) -> why fewer than the required options were found; covers the motor, propeller and pack roles,
# and "calibrated propeller": propellers the thrust-table gate offers (ruling FR-25: calibrated per propeller on maker
# tables from at least two motors, held-out rows within 15 %). Propellers count only where their hub fits the shaft of
# a catalogued motor at that size (ruling FR-15).
PROPULSION_GAPS: Final[dict[tuple[str, int], str]] = {
    ("propeller", 3): (
        "Only HQProp 3X3X4 (5mm hub) fits the M5 propeller shafts of the catalogued 3-inch motors (EMAX E3 1407 and "
        "E3 1507); the other catalogued 3-inch propellers (HQ Durable Prop T3X2X3, HQProp T3X2.9X3, HQProp "
        "T2.8X2.4X3) are T-mount (1.5 mm shaft). Searched for more 5 mm-hub 3-inch propellers with published mass: "
        "hqprop.com 3-inch category (the rest are T-mount, ducted or DJI Avata hubs; 3X3X3 for Avata 2 prints its "
        "weight without a unit), gfprops.com (specifications in images only). A T-mount 3-inch motor would "
        "pair with the three T-mount props, but none with published resistance and idle current was researched "
        "here (the EMAX E3 1106 page, 2-3 in props, was seen and not catalogued)."),
    ("calibrated propeller", 3): (
        "No maker thrust table for a catalogued 3-inch HQProp propeller, so none can be calibrated (ruling FR-25). "
        "Searched 2026-12-04: the Hobbywing FPV motor range (XRotor 2207.5, 2807, 2812, 3110, 3115, 3120 pages and "
        "their PDFs: 5 in and up); shop.emaxmodel.com refused automated reads (HTTP 429). Task 6 found only a "
        "maximum-throttle row on the EMAX E3 1407 page."),
    ("calibrated propeller", 4): (
        "HQProp 4X4.3X3V1S has maker tables from two EMAX E3 1507 KVs. Calibrated on both, its worst miss on its own "
        "rows is 11.4 % on thrust, 15.0 % on power and 9.4 % on rpm, but each KV's rows miss 15 % when judged on the "
        "fit made without them "
        "(the 2700KV rows come out high and the 3600KV rows low: the two KVs disagree by more than the fitted drive "
        "terms absorb; figures in the research doc, 'Thrust-table gate result'). The other catalogued 4-inch "
        "propellers have no maker table."),
    ("calibrated propeller", 5): (
        "No maker thrust table for a catalogued 5-inch HQProp propeller (ruling FR-25). Searched 2026-12-04: the "
        "Hobbywing XRotor 2207.5 1780KV / 1980KV specification and application PDFs list HQ4.9x3.7x3, HQ5.1x4x3 and "
        "HQ5037 (not catalogued) with no load table; shop.emaxmodel.com (E3 / ECO II 2207) refused automated reads "
        "(HTTP 429). Task 6 found only maximum-throttle rows on the EMAX E3 2207 page."),
    ("calibrated propeller", 6): (
        "No maker thrust table for a catalogued 6-inch HQProp propeller (ruling FR-25). Searched 2026-12-04: the "
        "Hobbywing FPV motor PDFs (tables at HQ7 and up only); shop.emaxmodel.com refused automated reads (HTTP "
        "429). Task 6 found only maximum-throttle rows on the EMAX E3 2207 / 2807 pages."),
    ("calibrated propeller", 7): (
        "Two calibrated 7-inch propellers (HQProp 7X3.5X3V1S and 7X4X3, Hobbywing XRotor 2807 tables at three KVs); "
        "HQProp 7X4.5 and 7X3.7X3 have no maker table. A further Hobbywing load sheet with HQ7x3.5x3 and HQ7x4x3 "
        "tables (https://www.hobbywing.com/uploads/file/20251208/d6f34378aa8258282a997ac3b8ae03dc.pdf) names no "
        "motor model, so its rows cannot be tied to a catalogued motor."),
}
