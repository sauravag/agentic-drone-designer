"""Researched FPV propellers (Task 6); every row is recorded in `docs/research/2026-12-03-fpv-propulsion.md`.

A propeller is admitted only with a published diameter, pitch, blade count and mass (spec §10.3: the generic BEMT
blade is scaled to them, so chord and twist are not needed). Each source's `note` quotes the maker page's description
lines. HQProp writes pitch without a unit; it is in inches, as in the product designation (e.g. "7X3.5X3" is 7 in
diameter, 3.5 in pitch, 3 blades). `hub_mount` is the page's "Shaft" line and `hub_shaft_mm` the shaft it fits:
"5mm" fits a 5 mm (M5) shaft; "2/1.5/2mm" and "1.5mm" are T-mount hubs that fit 1.5 mm shafts (ruling FR-15: a
propeller pairs only with a motor whose shaft its hub fits).

Family: all rows are HQProp poly-carbonate propellers, one family (HQPROP_PC_FAMILY). The family is gated by the
maker thrust tables in `thrust_tables.py` (4-inch with EMAX E3 1507 tables, 7-inch with Hobbywing XRotor 2807
tables); the research doc states which members have their own table.
"""

from typing import Final

from src.schemas.fpv_catalog.sourcing import quoted_source
from src.schemas.fpv_components import FpvPropeller
from src.units import G_TO_KG, INCH_TO_M

HQPROP: Final[str] = "HQProp"
HQPROP_PC_FAMILY: Final[str] = "HQProp poly-carbonate"
HQPROP_URL: Final[str] = "https://www.hqprop.com/"
TRANSCRIBED: Final[str] = "transcribed from the hqprop.com listing title and Description lines:"
PROP_FIGURES: Final[tuple[str, ...]] = (
    "family", "size_class_in", "diameter_m", "pitch_m", "blades", "mass_kg", "hub_mount", "hub_shaft_mm")
# The shaft each published hub fits: "5mm" is a 5 mm (M5) shaft; HQProp's T-mount hubs ("2/1.5/2mm": two 2 mm screw
# holes either side of a 1.5 mm shaft hole, and "1.5mm") fit a 1.5 mm shaft.
HUB_SHAFT_MM: Final[dict[str, float]] = {"5mm": 5.0, "2/1.5/2mm": 1.5, "1.5mm": 1.5}


def _hqprop(name: str, page: str, *, size_class: int, diameter_in: float, pitch_in: float, blades: int,
            mass_g: float, hub: str, quote: str) -> FpvPropeller:
    """An HQProp propeller from its product page's description and listing title."""
    return FpvPropeller(
        name=name, vendor=HQPROP, family=HQPROP_PC_FAMILY, size_class_in=size_class,
        diameter_m=diameter_in * INCH_TO_M, pitch_m=pitch_in * INCH_TO_M, blades=blades, mass_kg=mass_g * G_TO_KG,
        hub_mount=hub, hub_shaft_mm=HUB_SHAFT_MM[hub],
        sources=(quoted_source(f"{HQPROP_URL}{page}", PROP_FIGURES, f"{TRANSCRIBED} {quote}"),))


FPV_PROPELLERS: Final[tuple[FpvPropeller, ...]] = (
    # 3-inch
    _hqprop("HQProp 3X3X4", "hqprop-3x3x4-2cw2ccw-poly-carbonate-p0317.html", size_class=3, diameter_in=3.0,
            pitch_in=3.0, blades=4, mass_g=2.07, hub="5mm",
            quote="HQProp 3X3X4 (2CW+2CCW)-Poly Carbonate | Propeller Diameter: 3 inch | Pitch : 3 | Blades : 4 | "
                  "Weight : 2.07g | Shaft:5mm"),
    _hqprop("HQ Durable Prop T3X2X3", "hq-durable-prop-t3x2x3-2cw2ccw-poly-carbonate--p0365.html", size_class=3,
            diameter_in=3.0, pitch_in=2.0, blades=3, mass_g=1.2, hub="2/1.5/2mm",
            quote="HQ Durable Prop T3X2X3 （2CW+2CCW)-Poly Carbonate | Propeller Diameter: 3 inch | Pitch : 2 | "
                  "Blades :3 | Weight :1.2g | Shaft :2/1.5/2mm"),
    _hqprop("HQProp T3X2.9X3", "hqprop-t3x29x3-grey-2cw2ccw-poly-carbonate-p0497.html", size_class=3,
            diameter_in=3.0, pitch_in=2.9, blades=3, mass_g=1.7, hub="2/1.5/2mm",
            quote="HQProp T3X2.9X3 Grey (2CW+2CCW)-Poly Carbonate | Propeller Diameter: 3 inch | Pitch : 2.9 | "
                  "Blades :3 | Weight :1.7g | Shaft :2/1.5/2mm"),
    _hqprop("HQProp T2.8X2.4X3", "hqprop-t28x24x3-grey-2cw2ccw-poly-carbonate-p0463.html", size_class=3,
            diameter_in=2.8, pitch_in=2.4, blades=3, mass_g=1.83, hub="1.5mm",
            quote="HQProp T2.8X2.4X3 Grey (2CW+2CCW)-Poly Carbonate | Propeller Diameter: 2.8 inch | Pitch : 2.4 | "
                  "Blades :3 | Weight :1.83g | Shaft :1.5mm (2.8 in is size class 3)"),
    # 4-inch
    _hqprop("HQProp 4X4.3X3V1S", "hq-durable-prop-4x43x3v1s-2cw2ccw-poly-carbonate-p0184.html", size_class=4,
            diameter_in=4.0, pitch_in=4.3, blades=3, mass_g=2.24, hub="5mm",
            quote="HQProp 4X4.3X3V1S (2CW+2CCW)-Poly Carbonate | Propeller Diameter: 4 inch | Pitch : 4.3 | "
                  "Blades : 3 | Weight : 2.24g | Shaft :5mm"),
    _hqprop("HQProp 4X3X3", "hq-durable-prop-4x3x3-2cw2ccw-poly-carbonate-p0181.html", size_class=4,
            diameter_in=4.0, pitch_in=3.0, blades=3, mass_g=2.2, hub="5mm",
            quote="HQProp 4X3X3 (2CW+2CCW)-Poly Carbonate | Propeller Diameter: 4 inch | Pitch : 3 | Blades : 3 | "
                  "Weight :2.2g | Shaft :5mm"),
    _hqprop("HQProp 4X2.5", "hq-durable-prop-4x25grey-2cw2ccw-poly-carbonate-p0287.html", size_class=4,
            diameter_in=4.0, pitch_in=2.5, blades=2, mass_g=1.7, hub="5mm",
            quote="HQProp 4X2.5Grey （2CW+2CCW)-Poly Carbonate | Propeller Diameter: 4 inch | Pitch : 2.5 | "
                  "Blades : 2 | Weight : 1.7g | Shaft :5mm"),
    _hqprop("HQProp 4x2.5x3V2S", "hqprop-4x25x3v2s2cw2ccw-poly-carbonate-p0277.html", size_class=4,
            diameter_in=4.0, pitch_in=2.5, blades=3, mass_g=2.28, hub="5mm",
            quote="HQProp 4x2.5x3V2S（2CW+2CCW)-Poly Carbonate | Propeller Diameter: 4 inch | Pitch : 2.5 | "
                  "Blades :3 | Weight :2.28g | Shaft :5mm"),
    # 5-inch
    _hqprop("HQProp 5X4.3X3V1S", "hq-durable-prop-5x43x3v1s-2cw2ccw-poly-carbonate-p0048.html", size_class=5,
            diameter_in=5.0, pitch_in=4.3, blades=3, mass_g=3.81, hub="5mm",
            quote="HQProp 5X4.3X3V1S (2CW+2CCW)-Poly Carbonate | Propeller Diameter: 5 inch | Pitch : 4.3 | "
                  "Blades : 3 | Weight : 3.81g | Shaft :5mm"),
    _hqprop("HQProp 5X4.5X3V1S", "hq-durable-prop-5x45x3v1s-2cw2ccw-poly-carbonate-p0052.html", size_class=5,
            diameter_in=5.0, pitch_in=4.5, blades=3, mass_g=4.19, hub="5mm",
            quote="HQProp 5X4.5X3V1S (2CW+2CCW)-Poly Carbonate | Propeller Diameter: 5 inch | Pitch : 4.5 | "
                  "Blades : 3 | Weight : 4.19g | Shaft :5mm"),
    _hqprop("HQProp 5X4X3V1S", "hq-durable-prop-5x4x3v1s-2cw2ccw-poly-carbonate-p0078.html", size_class=5,
            diameter_in=5.0, pitch_in=4.0, blades=3, mass_g=4.74, hub="5mm",
            quote="HQProp 5X4X3V1S (2CW+2CCW)-Poly Carbonate | Propeller Diameter: 5 inch | Pitch : 4 | "
                  "Blades : 3 | Weight : 4.74g | Shaft :5mm"),
    _hqprop("HQProp 5X5X3V1S", "hq-durable-prop-5x5x3v1s-2cw2ccw-poly-carbonate-p0085.html", size_class=5,
            diameter_in=5.0, pitch_in=5.0, blades=3, mass_g=4.48, hub="5mm",
            quote="HQProp 5X5X3V1S (2CW+2CCW)-Poly Carbonate | Propeller Diameter: 5 inch | Pitch : 5 | "
                  "Blades : 3 | Weight :4.48g | Shaft :5mm"),
    # 6-inch
    _hqprop("HQProp 6X4X3V1S", "hq-durable-prop-6x4x3v1s-2cw2ccw-poly-carbonate-p0129.html", size_class=6,
            diameter_in=6.0, pitch_in=4.0, blades=3, mass_g=5.7, hub="5mm",
            quote="HQProp 6X4X3V1S (2CW+2CCW)-Poly Carbonate | Propeller Diameter: 6 inch | Pitch : 4 | "
                  "Blades : 3 | Weight : 5.7g | Shaft :5mm"),
    _hqprop("HQProp 6X3X3V1S", "hq-durable-prop-6x3x3v1s-2cw2ccw-poly-carbonate-p0172.html", size_class=6,
            diameter_in=6.0, pitch_in=3.0, blades=3, mass_g=5.87, hub="5mm",
            quote="HQProp 6X3X3V1S (2CW+2CCW)-Poly Carbonate | Propeller Diameter: 6 inch | Pitch : 3 | "
                  "Blades : 3 | Weight : 5.87g | Shaft :5mm"),
    _hqprop("HQProp 6X3.5X3", "hq-durable-prop-6x35x3-light-grey-2cw2ccw-poly-carbonate-popo-p0130.html",
            size_class=6, diameter_in=6.0, pitch_in=3.5, blades=3, mass_g=6.4, hub="5mm",
            quote="HQProp 6X3.5X3 Light Grey (2CW+2CCW)-Poly Carbonate-POPO | Propeller Diameter: 6 inch | "
                  "Pitch : 3.5 | Blades : 3 | Weight : 6.4g | Shaft :5mm"),
    _hqprop("HQProp 6X4.3", "hqprop6x43-p0392.html", size_class=6, diameter_in=6.0, pitch_in=4.3, blades=2,
            mass_g=4.7, hub="5mm",
            quote="HQProp 6X4.3 Grey (2CW+2CCW)-Poly Carbonate | Propeller Diameter: 6 inch | Pitch : 4.3 | "
                  "Blades :2 | Weight : 4.7g | Shaft :5mm"),
    # 7-inch
    _hqprop("HQProp 7X3.5X3V1S", "hq-durable-prop-7x35x3v1s-2cw2ccw-poly-carbonate-p0132.html", size_class=7,
            diameter_in=7.0, pitch_in=3.5, blades=3, mass_g=7.76, hub="5mm",
            quote="HQProp 7X3.5X3V1S (2CW+2CCW)-Poly Carbonate | Propeller Diameter: 7 inch | Pitch : 3.5 | "
                  "Blades : 3 | Weight : 7.76g | Shaft :5mm"),
    _hqprop("HQProp 7X4X3", "hq-durable-prop-7x4x3-light-grey-2cw2ccw-poly-carbonate-popo-p0133.html",
            size_class=7, diameter_in=7.0, pitch_in=4.0, blades=3, mass_g=9.7, hub="5mm",
            quote="HQProp 7X4X3 Light Grey (2CW+2CCW)-Poly Carbonate | Propeller Diameter: 7 inch | Pitch : 4 | "
                  "Blades : 3 | Weight : 9.7g | Shaft :5mm"),
    _hqprop("HQProp 7X4.5", "hq-durable-prop-7x45-light-grey-2cw2ccw-poly-carbonate-popo-p0205.html",
            size_class=7, diameter_in=7.0, pitch_in=4.5, blades=2, mass_g=6.6, hub="5mm",
            quote="HQProp 7X4.5 Light Grey (2CW+2CCW)-Poly Carbonate-POPO | Propeller Diameter: 7 inch | "
                  "Pitch : 4.5 | Blades : 2 | Weight : 6.6 g | Shaft :5mm"),
    _hqprop("HQProp 7X3.7X3", "hqprop-7x37x3-grey-2cw2ccw-poly-carbonate-p0394.html", size_class=7,
            diameter_in=7.0, pitch_in=3.7, blades=3, mass_g=8.2, hub="5mm",
            quote="HQProp 7X3.7X3 Grey (2CW+2CCW)-Poly Carbonate | Propeller Diameter: 7 inch | Pitch : 3.7 | "
                  "Blades : 3 | Weight : 8.2g | Shaft :5mm"),
)
