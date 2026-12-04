"""Researched FPV 4-in-1 ESCs (Task 6); every row is recorded in `docs/research/2026-12-03-fpv-propulsion.md`.

One 4-in-1 ESC serves four motors (spec §10.1); `continuous_current_a` is per channel ("65Ax4" is 65 A on each of four
channels). Figures come from the Hobbywing product page and its linked user manual. Where the two disagree, the
conservative figure is taken and both are quoted: the G2 65A page gives "60Ax4" continuous against the manual's
"65A" (60 A is taken), and the 80A Lite page gives 39 g against the manual's 41.3 g (41.3 g is taken).
"""

from typing import Final

from src.schemas.fpv_catalog.sourcing import quoted_source
from src.schemas.fpv_components import FpvEsc
from src.units import G_TO_KG

HOBBYWING: Final[str] = "Hobbywing"
PAGE_FIGURES: Final[tuple[str, ...]] = ("continuous_current_a", "burst_current_a", "cells_min", "cells_max",
                                        "mass_kg")
MOUNT_FIGURES: Final[tuple[str, ...]] = ("mount_pattern",)
G2_MANUAL_URL: Final[str] = "https://hobbywing.com/en/uploads/file/20250324/715cf619a357b18a11761e3bb13e4f6d.pdf"
LITE_65A_MANUAL_URL: Final[str] = (
    "https://hobbywing.com/en/uploads/file/20251120/bb78608ce6a12ed90ede04a04c8f5dd1.pdf")
PAGE_TABLE: Final[str] = "transcribed from the product page spec table: "
MANUAL_TABLE: Final[str] = "transcribed from the manual Specifications table: "
LITE_80A_MANUAL_URL: Final[str] = (
    "https://hobbywing.com/en/uploads/file/20251120/c57cd3bc9acd0a77b94a068328483395.pdf")

FPV_ESCS: Final[tuple[FpvEsc, ...]] = (
    FpvEsc(
        name="Hobbywing XRotor FPV G2 45A 4in1 ESC", vendor=HOBBYWING, continuous_current_a=45.0,
        burst_current_a=60.0, cells_min=3, cells_max=6, mass_kg=12.0 * G_TO_KG, mount_pattern="20x20",
        sources=(quoted_source("https://hobbywing.com/en/products/xrotor-fpv-g2-45a-4in1-esc", PAGE_FIGURES,
                               PAGE_TABLE + "Cont./Peak Current | 45Ax4/60Ax4 | Input Voltage | 3-6S LiPo | "
                               "Size & Weight | "
                               "40x33x5mm | 12g"),
                 quoted_source(G2_MANUAL_URL, MOUNT_FIGURES,
                               MANUAL_TABLE + "XRotor FPV G2 ESC (4in1) - 45A | Mounting Hole | 20x20mm M3"))),
    FpvEsc(
        name="Hobbywing XRotor FPV G2 65A 4in1 ESC", vendor=HOBBYWING, continuous_current_a=60.0,
        burst_current_a=80.0, cells_min=3, cells_max=6, mass_kg=15.0 * G_TO_KG, mount_pattern="30.5x30.5",
        sources=(quoted_source("https://hobbywing.com/en/products/xrotor-fpv-g2-65a-4in1-esc268", PAGE_FIGURES,
                               PAGE_TABLE + "Cont./Peak Current | 60Ax4/ 80Ax4 | Input "
                               "Voltage | 3-6S Lipo | Size & Weight | 52x42x6.6mm | 15g"),
                 quoted_source(G2_MANUAL_URL, MOUNT_FIGURES,
                               MANUAL_TABLE + "XRotor FPV G2 ESC (4in1) - 65A | 65A | "
                               "80A | 5V@0.6A | 3-6S | 15g | 52x42x6.6mm | Mounting Hole 30.5x30.5mm"))),
    FpvEsc(
        name="Hobbywing XRotor 65A 4in1 6S Lite AT RTF", vendor=HOBBYWING, continuous_current_a=65.0,
        burst_current_a=80.0, cells_min=4, cells_max=6, mass_kg=15.0 * G_TO_KG, mount_pattern="30.5x30.5",
        sources=(quoted_source("https://hobbywing.com/en/products/xrotor-65a-4in1-6s-lite-at-rtf", PAGE_FIGURES,
                               PAGE_TABLE + "Cont./Peak Current | Input Voltage | 65Ax4/80Ax4 | 4-6S LiPo | "
                               "Size & Weight | "
                               "44x42x5.86mm | 15g"),
                 quoted_source(LITE_65A_MANUAL_URL, MOUNT_FIGURES,
                               "transcribed from the manual (page 3): XROTOR-65A-4in1-Lite-6S-AT/BLS-RTF ... "
                               "Mounting Hole Spacing: 30.5mm × 30.5mm"))),
    FpvEsc(
        name="Hobbywing XRotor 80A 4in1 8S Lite AT RTF", vendor=HOBBYWING, continuous_current_a=80.0,
        burst_current_a=100.0, cells_min=4, cells_max=8, mass_kg=41.3 * G_TO_KG, mount_pattern="30.5x30.5",
        sources=(quoted_source("https://hobbywing.com/en/products/xrotor-80a-4in1-8s-lite-at-rtf",
                               ("continuous_current_a", "burst_current_a", "cells_min", "cells_max"),
                               PAGE_TABLE + "Cont./Peak Current | Input Voltage | 80Ax4/100Ax4 | 4-8S LiPo | "
                               "Size & Weight | "
                               "56x57x7mm | 39g"),
                 quoted_source(LITE_80A_MANUAL_URL, ("mass_kg", "mount_pattern"),
                               "transcribed from the manual Specifications table and the motor-wiring drawing: "
                               "80A-4in1-Lite-AT | 80A | 100A | None | 4-8S LiPo | 41.3g | 56.1*52*7mm; drawing "
                               "label 30.5mm (hole spacing)"))),
)
