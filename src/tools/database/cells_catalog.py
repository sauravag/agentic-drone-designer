"""The cells packs are built from (Task 13j): named cells read from their makers' sheets, and the per-cell shares of
named packs. Every figure is the source's own, or computed from its own figures (the arithmetic is in the row's
`*_basis` text). The research behind them: docs/research/2026-12-27-battery-cells-and-packs.md.

Rules for the rows:
- Li-ion cells (`cell_class` "energy" / "power"): only a cell whose maker's sheet was opened and read. Mass is the
  sheet's maximum (nominal + tolerance where only a tolerance is printed); length and diameter likewise. Energy is the
  sheet's typical (rated) figure, or rated Ah x nominal V where it prints none. `max_current_a` is the maker's maximum
  continuous discharge WITHOUT a temperature cut-off where the sheet gives one; a higher rating with a cut-off or a
  pulse limit is `peak_current_a`, recorded but not used for sizing. The class is CELL_CLASS_BASIS's
  (src/tools/database/pack_rules.py).
- Pack rows (`cell_class` "pack": LiPo, high-voltage LiPo, semi-solid-state): no cell datasheet of these was read, so
  each row is one named pack over its cell count: its stated Wh / cells, stated mass / cells, and its box split along
  its shortest side into the cells (a stand-in arrangement; the volume is the pack's own). The mass is already a
  pack's, so no overhead factor is added (pack_rules.pack_mass_kg). The current is the maker's stated PACK limit in
  amps where one is stated, else the label's C-rate x Ah; the class ceiling applies on top.
- Only cells with a nominal voltage of 3.6 V are entered among the cylindrical ones (EXCLUDED_CELLS says why each
  other one is out): every other nominal voltage is a voltage class of its own, which the propulsion matcher searches
  at every offered series count.
"""

from typing import Final, Optional

from src.schemas.components import Cell

READ_ON: Final[str] = "undated (read 2026-12-27)"
MM: Final[float] = 1e-3
G: Final[float] = 1e-3

# ----------------------------------------------------------------------------------------------- sources ---
MOLICEL_M35A: Final[str] = "https://cdn.shopify.com/s/files/1/1820/0269/files/INR18650M35A-V3-80096.pdf"
MOLICEL_P30B: Final[str] = "https://fsaeonline.com/content/INR-18650-P30B-80111.pdf"
MOLICEL_P42A: Final[str] = "https://www.rcscomponents.kiev.ua/datasheets/INR21700P42A-V4-80092.pdf"
MOLICEL_P45B: Final[str] = "https://www.kronium.cz/uploads/p45b-datasheet.pdf"
MOLICEL_P50B: Final[str] = "https://www.fsaeonline.com/content/Molicel-TDS--INR-21700-P50B-80122.pdf"
MOLICEL_M65A: Final[str] = "https://www.nkon.nl/es/amfile/file/download/file/1790/product/6040/"
TENPOWER_60XG: Final[str] = "https://www.nkon.nl/fr/amfile/file/download/file/1843/product/6073/"
SAMSUNG_40T: Final[str] = "https://piekarz.pl/pdf/50840"
AMPRIUS_CATALOG: Final[str] = "https://amprius.com/documents/Amprius_Product_Catalog.pdf"
AMPRIUS_CATALOG_DATE: Final[str] = "Product Portfolio Q4 2026 (PDF modified 2026-11-16)"
AMPRIUS_SA17: Final[str] = "https://kulr.ai/wp-content/uploads/2025/08/Amprius-SA-17-Datasheet.pdf"
GENS_ACE_2200_3S: Final[str] = ("https://genstattu.com/gens-ace-2200mah-3s-11-1v-25c-g-tech-lipo-battery-pack-with-ec3-"
                                "plug-for-rc-plane/")
TATTU_4S_5200: Final[str] = ("https://www.grepow.com/uav-battery/tattu-g-tech-4s-5200mah-14-8v-35c-lipo-drone-"
                              "battery.html")
TATTU_6S_6000: Final[str] = "https://www.grepow.com/uav-battery/tattu-6s-6000mah-22-2v-35c-lipo-drone-battery.html"
TATTU_6S_10000: Final[str] = "https://grepow.com/uav-battery/tattu-g-tech-6s-10000mah-22-2v-30c-lipo-drone-battery.html"
TATTU_PLUS_16000: Final[str] = "https://genstattu.com/tattu-plus-16000mah-6s-15c-22-2v-lipo-battery-pack-with-xt90s/"
TATTU_PLUS_22000: Final[str] = "https://genstattu.com/ta-p2-25c-22000-6s1p-as150.html"
TATTU_6S_30000: Final[str] = ("https://www.grepow.com/uav-battery/tattu-g-tech-6s-30000mah-22-2v-25c-lipo-drone-"
                               "battery.html")
TATTU_HV_22000: Final[str] = "https://store.foxtech.com/tattu-hv-series-6s-22000mah-25c-uav-drone-battery"
TATTU_HV_NEWS: Final[str] = "https://www.grepow.com/battery-news/tattu-6s-high-voltage-uav-drone-battery.html"
GREPOW_380: Final[str] = ("https://www.grepow.com/semi-solid-state-battery/380wh-kg-series-high-energy-density-"
                          "battery-pack.html")
GREPOW_330: Final[str] = ("https://grepow.com/semi-solid-state-battery/330wh-kg-series-high-energy-density-battery-"
                          "pack.html")
TATTU_350: Final[str] = ("https://tattuworld.com/semi-solid-state-battery/semi-solid-350wh-kg-33000mah-44-4v-10c-12s-"
                         "battery.html")
WEB_PAGE: Final[str] = "maker's web page (no revision printed)"

PACK_ROW_NOTE: Final[str] = ("per-cell share of the named pack (its stated Wh, mass and box over its {cells} cells); "
                             "the mass is a pack's already, so no overhead factor is added")
LIPO_CHARGE_STAND_IN: Final[str] = (
    "4.2 V charge: labelled stand-in; this page does not state it, the maker's Tattu Plus 6S pages state 25.2 V (4.2 V "
    "per cell) for its LiPo packs")

Peak = Optional[tuple[float, str]]


def _cylinder(name: str, maker: str, cell_class: str, ah: tuple[float, str], wh: float, mass: tuple[float, str],
              current: tuple[float, str], size_mm: tuple[float, float], source: tuple[str, str, str],
              peak: Peak = None, tentative: bool = False) -> Cell:
    """A 3.6 V cylindrical Li-ion cell: (value, the sheet's words) pairs; size (length, diameter) maxima in mm;
    source (URL, revision, date)."""
    length_mm, diameter_mm = size_mm
    url, revision, date = source
    return Cell(name=name, maker=maker, chemistry="li_ion", cell_class=cell_class, nominal_voltage_v=3.6,
                max_voltage_v=4.2, capacity_wh=wh, capacity_ah=ah[0], capacity_basis=ah[1],
                mass_kg=round(mass[0] * G, 7),
                mass_basis=mass[1], max_current_a=current[0], current_basis=current[1],
                peak_current_a=peak[0] if peak else None, peak_current_basis=peak[1] if peak else None,
                length_m=round(length_mm * MM, 7), width_m=round(diameter_mm * MM, 7),
                height_m=round(diameter_mm * MM, 7), source=url,
                source_revision=revision, source_date=date, tentative=tentative)


def _pack_share(name: str, chemistry: str, cells: int, pack: tuple[float, float, float],
                box_mm: tuple[float, float, float], current: tuple[float, str], source: tuple[str, str, str],
                volts: tuple[float, float] = (3.7, 4.2), peak: Peak = None, extra_note: str = "") -> Cell:
    """A named pack's per-cell share. `pack`: (Ah, Wh, mass g) as stated (Wh computed as Ah x nominal V where the
    page gives none); its box split along its shortest side; `volts`: (nominal, charged) per cell."""
    ah, wh, grams = pack
    long, mid, short = sorted(box_mm, reverse=True)
    url, revision, date = source
    note: str = PACK_ROW_NOTE.format(cells=cells) + (f"; {extra_note}" if extra_note else "")
    return Cell(name=name, maker="Gens Ace" if name.startswith("Gens Ace") else "Tattu (Grepow)", chemistry=chemistry,
                cell_class="pack", nominal_voltage_v=volts[0], max_voltage_v=volts[1], capacity_wh=round(wh / cells, 9),
                capacity_ah=ah, capacity_basis=f"pack {ah:g} Ah {cells}S, {wh:g} Wh",
                mass_kg=round(grams / cells * G, 9),
                mass_basis=f"stated pack mass {grams:g} g / {cells}", max_current_a=current[0],
                current_basis=current[1], peak_current_a=peak[0] if peak else None,
                peak_current_basis=peak[1] if peak else None, length_m=round(long * MM, 7),
                width_m=round(mid * MM, 7), height_m=round(short / cells * MM, 9), source=url,
                source_revision=revision, source_date=date, note=note)


# ------------------------------------------------------------------------------------- Li-ion cylindrical ---
LI_ION_CELLS: Final[tuple[Cell, ...]] = (
    _cylinder("Molicel INR-18650-M35A", "Molicel", "energy",
              (3.45, "3.45 Ah typical (3.35 Ah minimum); rate not printed"), 12.5, (48.0, "48 g (Max)"),
              (10.0, "Continuous Discharge Current Maximum 10 A (no temperature condition printed)"), (65.2, 18.6),
              (MOLICEL_M35A, "no version printed (file INR18650M35A-V3-80096)", READ_ON)),
    _cylinder("Molicel INR-18650-P30B", "Molicel", "power", (3.0, "3.0 Ah typical (2.9 Ah minimum)"), 10.8,
              (47.0, "47 g (Max)"), (30.0, "Discharge Current Continuous 30 A (80 °C cut-off); the sheet gives no "
                                     "rating without a cut-off"), (65.2, 18.6),
              (MOLICEL_P30B, "Version 1.0", READ_ON)),
    _cylinder("Molicel INR-21700-P42A", "Molicel", "power", (4.2, "4.2 Ah typical (4.0 Ah minimum)"), 15.5,
              (70.0, "70 g (Max)"), (45.0, "Discharge Current Continuous 45 A (no temperature condition printed)"),
              (70.2, 21.7), (MOLICEL_P42A, "V4 (file INR21700P42A-V4-80092)", READ_ON)),
    _cylinder("Molicel INR-21700-P45B", "Molicel", "power",
              (4.5, "4.5 Ah typical (4.35 Ah minimum) at 0.9 A to 2.5 V, 23 °C; energy 4.5 Ah x 3.6 V"), 16.2,
              (70.0, "70.0 g (Max)"), (45.0, "Maximum continuous discharging current 45 A, cycle life reduced at high "
                                       "rates; cell surface limit 80 °C"), (70.15, 21.55),
              (MOLICEL_P45B, "Cell Specifications INR21700P45B-01 Ver. 0.2", READ_ON), tentative=True),
    _cylinder("Molicel INR-21700-P50B", "Molicel", "power", (5.0, "5.0 Ah typical (4.85 Ah minimum)"), 18.0,
              (71.0, "71 g (Max)"), (60.0, "Discharge Current (80 °C cut-off) Continuous 60 A; the sheet gives no "
                                     "rating without a cut-off"), (70.15, 21.55),
              (MOLICEL_P50B, "Version 1.1", READ_ON)),
    _cylinder("Molicel INR-21700-M65A", "Molicel", "energy",
              (6.5, "6.5 Ah typical (6.4 Ah minimum) at 1.3 A to 2.5 V, 23 °C; energy 6.5 Ah x 3.6 V"), 23.4,
              (76.5, "74.5 ± 2.0 g"), (26.0, "Maximum continuous discharging current 26.0 A, cycle life reduced at "
                                       "high rates"), (70.9, 21.55),
              (MOLICEL_M65A, "Approval Sheet (Tentative) INR21700M65A-01 Rev 0.1", "2026-02-26"), tentative=True),
    _cylinder("Tenpower INR21700-60XG", "Tenpower", "power",
              (6.0, "6.0 Ah nominal (5.9 Ah minimum) at 0.2C to 2.5 V; energy 6.0 Ah x 3.6 V"), 21.6,
              (76.0, "76.0 g max"), (40.0, "Max. continuous discharge 40 A without temperature cut off"),
              (70.5, 21.5), (TENPOWER_60XG, "Spec INR21700-60XG V0.1 draft", "2025-12-09 (effective date)"),
              peak=(60.0, "60 A with 75 °C temperature cut-off"), tentative=True),
    _cylinder("Samsung INR21700-40T", "Samsung SDI", "power",
              (4.0, "4.0 Ah minimum standard capacity at 0.2C to 2.5 V (no typical printed); energy 4.0 Ah x 3.6 V"),
              14.4, (70.0, "70.0 g max"), (35.0, "Max. continuous discharge 35 A without temperature cut"),
              (70.3, 21.22), (SAMSUNG_40T, "Spec INR21700-40T Version 0.0", "2017-12"),
              peak=(45.0, "45 A with 80 °C temperature cut")),
    _cylinder("Amprius SA124", "Amprius", "power", (5.0, "5000 mAh typical at C/5 (4950 mAh minimum)"), 18.0,
              (71.0, "69.0 ± 2.0 g"), (50.0, "Discharge Current Max Continuous 50.0 A (10C)"), (71.1, 21.9),
              (AMPRIUS_CATALOG, "AMP-TDS-SA124-R1", AMPRIUS_CATALOG_DATE), peak=(100.0, "Max Pulse 100 A (3 s)")),
    _cylinder("Amprius SA17", "Amprius", "energy", (6.0, "6000 mAh typical at C/5 (5850 mAh minimum)"), 21.6,
              (75.0, "74 ± 1 g"), (18.0, "Discharge Current Max Continuous 18 A (3C)"), (71.15, 21.85),
              (AMPRIUS_SA17, "AMP-TDS-SA17-R4", "Q3 2025"), peak=(30.0, "Max Pulse (≤ 30 s) 30 A (5C)")),
)

# Amprius SA08 (silicon-anode Li-ion pouch, 3.40 V): the one large-format Li-ion pouch with a maker's sheet that was
# read; it replaces the estimated 10 Ah pouch row. L1 x W1 x T1 maxima (T1 at 30 % SOC).
SA08_POUCH: Final[Cell] = Cell(
    name="Amprius SA08 pouch", maker="Amprius", chemistry="li_ion", cell_class="power", nominal_voltage_v=3.40,
    max_voltage_v=4.20, capacity_wh=37.57, capacity_ah=11.05, capacity_basis="11050 mAh / 37.57 Wh typical at C/5 "
    "(10800 mAh minimum)", mass_kg=0.1085, mass_basis="106.5 ± 2 g", max_current_a=54.0,
    current_basis="Discharge Current Max Continuous 54.0 A (5C)", peak_current_a=86.4,
    peak_current_basis="Max Pulse (≤ 30 s) 86.4 A (8C)", length_m=0.1455, width_m=0.0535, height_m=0.0065,
    source=AMPRIUS_CATALOG, source_revision="AMP-TDS-SA08-R6", source_date=AMPRIUS_CATALOG_DATE)

# ----------------------------------------------------------------------------------- LiPo (pack shares) ---
LIPO_CELLS: Final[tuple[Cell, ...]] = (
    _pack_share("Gens Ace G-Tech 2200mAh 3S 25C cell", "lipo", 3, (2.2, 24.42, 169.0), (107, 33, 23),
                (55.0, "no amp limit stated: label 25C x 2.2 Ah (a small plain pack); 50C burst on the label"),
                (GENS_ACE_2200_3S, WEB_PAGE, READ_ON), extra_note="charge 4.2 V per cell stated"),
    _pack_share("Tattu G-Tech 5200mAh 4S 35C cell", "lipo", 4, (5.2, 76.96, 436.5), (133, 45, 33.5),
                (182.0, "no amp limit stated: label 35C x 5.2 Ah (a small plain pack)"),
                (TATTU_4S_5200, WEB_PAGE, READ_ON), extra_note=LIPO_CHARGE_STAND_IN),
    _pack_share("Tattu 6000mAh 6S 35C cell", "lipo", 6, (6.0, 133.2, 885.0), (148, 45, 59),
                (210.0, "no amp limit stated: label 35C x 6.0 Ah (a small plain pack)"),
                (TATTU_6S_6000, WEB_PAGE, READ_ON), extra_note=LIPO_CHARGE_STAND_IN),
    _pack_share("Tattu G-Tech 10000mAh 6S 30C cell", "lipo", 6, (10.0, 222.0, 1350.0), (176, 66, 58),
                (300.0, "no amp limit stated: label 30C x 10 Ah (a small plain pack)"),
                (TATTU_6S_10000, WEB_PAGE, READ_ON), extra_note=LIPO_CHARGE_STAND_IN),
    _pack_share("Tattu Plus 16000mAh 6S 15C cell", "lipo", 6, (16.0, 355.2, 1932.0), (203, 82, 70),
                (60.0, "stated pack max continuous discharge current 60 A (3.75C)"),
                (TATTU_PLUS_16000, WEB_PAGE, READ_ON), peak=(90.0, "pulse 90 A"),
                extra_note="a smart pack: its electronics are in the stated mass; charge 4.2 V per cell (25.2 V) "
                           "stated"),
    _pack_share("Tattu Plus 22000mAh 6S 25C cell", "lipo", 6, (22.0, 488.4, 2650.0), (214, 96, 68),
                (80.0, "stated pack max continuous discharge current 80 A (3.6C)"),
                (TATTU_PLUS_22000, WEB_PAGE, READ_ON), peak=(120.0, "pulse 120 A"),
                extra_note="a smart pack: its electronics are in the stated mass; charge 4.2 V per cell stated"),
    _pack_share("Tattu G-Tech 30000mAh 6S 25C cell", "lipo", 6, (30.0, 666.0, 3494.0), (216, 125, 61),
                (750.0, "no amp limit stated: label 25C x 30 Ah; a large pack, so the large-pack ceiling governs"),
                (TATTU_6S_30000, WEB_PAGE, READ_ON), extra_note=LIPO_CHARGE_STAND_IN),
)

# ------------------------------------------------------------- high-voltage LiPo and semi-solid (asked for) ---
HV_VOLTS: Final[tuple[float, float]] = (3.8, 4.35)  # 22.8 V nominal and 26.1 V charged over 6
LIPO_HV_CELLS: Final[tuple[Cell, ...]] = (
    _pack_share("Tattu HV 22000mAh 6S 25C cell", "lipo_hv", 6, (22.0, 501.6, 2400.0), (207, 98, 66.5),
                (60.0, "stated 60 A (2.73C) at 10-45 °C; 0.5C at 0-10 °C; 0.2C at -20-0 °C"),
                (TATTU_HV_22000, "reseller's page (store.foxtech.com), no revision printed", READ_ON), volts=HV_VOLTS,
                peak=(100.0, "100 A for 3 s or less"),
                extra_note="22.8 V nominal, 26.1 V charged; pack discharge cut-off 19.2 V (3.2 V per cell)"),
    _pack_share("Tattu HV 23000mAh 6S 25C cell", "lipo_hv", 6, (23.0, 524.4, 2470.0), (207, 90, 62),
                (575.0, "no amp limit stated: label 25C x 23 Ah; the class ceiling governs"),
                (TATTU_HV_NEWS, "news article, no revision", "2020-04-27"), volts=HV_VOLTS,
                extra_note="22.8 V nominal, 4.35 V per cell charged"),
    _pack_share("Tattu HV 25000mAh 6S 10C cell", "lipo_hv", 6, (25.0, 570.0, 2577.0), (207, 91, 65),
                (250.0, "no amp limit stated: label 10C x 25 Ah; the class ceiling governs"),
                (TATTU_HV_NEWS, "news article, no revision", "2020-04-27"), volts=HV_VOLTS,
                extra_note="22.8 V nominal, 4.35 V per cell charged"),
)
SEMI_SOLID_CELLS: Final[tuple[Cell, ...]] = (
    _pack_share("Tattu 380Wh/kg-series 12000mAh 6S cell", "semi_solid", 6, (12.0, 266.4, 860.0), (192, 71.5, 32),
                (36.0, "series table's continuous column 36 A (headed '3C'; the series text says 'continuous "
                       "discharge rate of 1C')"),
                (GREPOW_380, "series table TARBG3812K06S10X, no revision", READ_ON), peak=(120.0, "120 A peak column"),
                extra_note="land-off 17.16 V (2.86 V per cell); charge 4.20 V per cell from the series' 12S retail "
                           "page (50.4 V)"),
    _pack_share("Tattu 330Wh/kg-series 33000mAh 6S cell", "semi_solid", 6, (33.0, 732.6, 2324.0), (207, 91.5, 62.1),
                (99.0, "series table's continuous column 99 A (headed '3C'; the text says '1-3C')"),
                (GREPOW_330, "series table TARBG3333K06S10X, no revision", READ_ON),
                peak=(330.0, "330 A for 15 s or less"),
                extra_note="land-off 17.7 V (2.95 V per cell); charge voltage not stated: 4.20 V per cell from the "
                           "maker's semi-solid 12S pages (labelled stand-in)"),
    _pack_share("Tattu 350Wh/kg 33000mAh 12S cell", "semi_solid", 12, (33.0, 1465.2, 4557.0), (212, 89.5, 118.4),
                (33.0, "stated max continuous 33 A (1.0C)"), (TATTU_350, WEB_PAGE, READ_ON),
                peak=(330.0, "330 A for 15 s or less"),
                extra_note="33 Ah at 0.5C; charge 4.20 V per cell; discharge cut-off 30 V (2.50 V per cell), range "
                           "text 2.75 V; computed 322 Wh/kg, not the 350 in its name"),
)

CELLS: Final[tuple[Cell, ...]] = (*LI_ION_CELLS, SA08_POUCH, *LIPO_CELLS, *LIPO_HV_CELLS, *SEMI_SOLID_CELLS)

# The cells read but left out, and why (docs/research/2026-12-27-battery-cells-and-packs.md has their figures).
EXCLUDED_CELLS: Final[dict[str, str]] = {
    "LG INR18650 MJ1": "nominal 3.635 V (a voltage class of its own); Molicel M35A matches it (260 Wh/kg, 10 A)",
    "Panasonic NCR18650GA": "no revision or date on the sheet; Molicel M35A beats it (260 vs 251 Wh/kg, both 10 A)",
    "Amprius SA110": "nominal 3.52 V (a voltage class of its own); the best 18650 read (293 Wh/kg, 12 A)",
    "Amprius SA112": "nominal 3.46 V (a voltage class of its own); 313 Wh/kg, 13 A (2C)",
    "Amprius SA117": "nominal 3.52 V (a voltage class of its own)",
    "LG INR21700M58T": "nominal 3.59 V (a voltage class of its own)",
    "EVE INR21700/50E": "nominal 3.65 V (a voltage class of its own)",
    "Samsung INR21700-50E": "nominal 3.63 V (a voltage class of its own)",
    "Ampace 21700A (JP40)": "nominal 3.7 V (a voltage class of its own)",
    "Samsung INR21700-53G": "the sheet states no continuous discharge current",
    "Sony/Murata US18650VTC6": "the technical information states no continuous discharge current; average mass only",
    "Samsung INR21700-50S": "its mass is not in a Samsung document (retailer figures only)",
    "EVE INR21700/50PL": "125 A is stated as 'Maximum Discharge' with a 75-80 °C cut-off, not as continuous",
    "Molicel INR-18650-P28A": "typical mass only, and 35 A is 'Discharge Current Maximum', not continuous",
    "BAK N21700CG-50E": "its 15 A is stated '25 °C, not for cycle'",
    "Molicel INR-21700-P60C, P30S, P50S": "product page only (datasheet not opened)",
    "Tesla 4680 / any 4680 NMC cell": "no purchasable cell with a public datasheet",
    "Li-ion pouch 50 Ah and 100 Ah": ("no large-format Li-ion pouch datasheet of 3.6 V was read (Amprius SA134, 35.4 Ah, "
                                      "is 3.50 V)"),
}
