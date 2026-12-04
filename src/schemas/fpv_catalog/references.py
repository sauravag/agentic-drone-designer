"""Commercial frames and builds and published practice defaults (Task 5); every row and gap is recorded in
`docs/research/2026-12-03-fpv-references.md`.

Each source's `note` quotes the page text that backs its figures (review M2: the schema matches field names only, so
the quote is the human check). Masses are written in grams as published and converted with G_TO_KG.
A frame's or build's prop size is its class by the propeller rule (SIZE_CLASS_HALF_WIDTH_IN): 3.5 in is class 4.
A frame that states a prop range belongs to the class of the smallest prop it states (ruling FR-12: it is built to
fit that prop), so MOZ7's "7-7.5 inches" is class 7.
Builds (ruling FR-11): every build on the cited maker freestyle listing whose props fall in the class is included,
sold-out pages too; the research doc lists every excluded build with its reason.
"""

import datetime as dt
from typing import Final

from src.schemas.fpv_components import FpvSource
from src.schemas.fpv_references import CommercialBuild, CommercialFrame, PracticeDefault
from src.units import G_TO_KG

RETRIEVED: Final[dt.date] = dt.date(2026, 12, 4)

FRAME_FIGURES: Final[tuple[str, ...]] = ("prop_size_in", "mass_kg", "wheelbase_mm", "arm_thickness_mm")
FRAME_FIGURES_NO_ARM: Final[tuple[str, ...]] = ("prop_size_in", "mass_kg", "wheelbase_mm")
BUILD_FIGURES: Final[tuple[str, ...]] = ("category", "prop_size_in", "all_up_weight_kg", "pack_name")

IFLIGHT_FREESTYLE_SERIES_URL: Final[str] = (
    "https://shop.iflight.com/FPV-Products--cat424/drones/freestyle-quads-cat29")
IFLIGHT_TITAN_X5_FRAME_URL: Final[str] = "https://shop.iflight.com/TITAN-X5-Frame-Pro4102"
OSCAR_LIANG_MOTORS_URL: Final[str] = "https://oscarliang.com/motors/"


def _source(url: str, figures: tuple[str, ...], quote: str) -> FpvSource:
    return FpvSource(url=url, retrieved=RETRIEVED, figures=figures, note=quote)


COMMERCIAL_FRAMES: Final[tuple[CommercialFrame, ...]] = (
    # 3-inch
    CommercialFrame(
        name="FlyFishRC Volador VX3 O4 Pro", vendor="FlyFishRC", prop_size_in=3, mass_kg=68.3 * G_TO_KG,
        wheelbase_mm=144.0, arm_thickness_mm=3.5,
        sources=(_source("https://www.flyfishrc.com/en/product/Store/Frames/Volador-Frame/"
                         "Volador-VX3-O4-Pro-Freestyle-Frame-Kit", FRAME_FIGURES,
                         "Propeller size: 3 inch | VX3 Weight: 68.3g(with TPU parts) | "
                         "VX3 Total Dimensions:118mm*135mm Wheelbase:144mm | Arm Thickness: 3.5mm"),)),
    CommercialFrame(
        name="GEPRC GEP-CL30 V3", vendor="GEPRC", prop_size_in=3, mass_kg=78.0 * G_TO_KG, wheelbase_mm=128.0,
        sources=(_source("https://geprc.com/product/gep-cl30-v3-frame/", FRAME_FIGURES_NO_ARM,
                         "Compatible propellers: 3-inch | Frame Weight: 78g±2 | Wheelbase Dimension: 128mm"),)),
    # 4-inch
    CommercialFrame(
        name="FlyFishRC Atlas 4 LR O4 Pro", vendor="FlyFishRC", prop_size_in=4, mass_kg=55.6 * G_TO_KG,
        wheelbase_mm=173.0, arm_thickness_mm=3.5,
        sources=(_source("https://www.flyfishrc.com/en/product/Atlas-4-LR-O4-Pro-FPV-Frame-Kit", FRAME_FIGURES,
                         "Propeller size: 4inch | Weight: 55.6g(with TPU parts) | Wheelbase: 173mm | "
                         "Arm thickness: 3.5mm"),)),
    CommercialFrame(
        name="FlyFishRC Volador VD4 O4 Pro", vendor="FlyFishRC", prop_size_in=4, mass_kg=127.0 * G_TO_KG,
        wheelbase_mm=183.0, arm_thickness_mm=4.0,
        sources=(_source("https://www.flyfishrc.com/en/product/Volador-VD4-O4-Pro-Deadcat-FPV-T700-Frame-Kit",
                         FRAME_FIGURES, "Propeller Size: 4 inch | Weight: Approx. 127g (including printed parts) | "
                                        "Wheelbase: 183mm | Arm Thickness: 4mm"),)),
    CommercialFrame(
        name="iFlight TITAN X3", vendor="iFlight", prop_size_in=4, mass_kg=122.0 * G_TO_KG, wheelbase_mm=167.0,
        arm_thickness_mm=4.0,
        sources=(_source("https://shop.iflight.com/TITAN-X3-Frame-Kit-Pro4101", FRAME_FIGURES,
                         "The TITAN X3 pairs a compact 3.5-inch Deadcat layout ... | Weight: 122g±5g | "
                         "Frame wheelbase: 167mm | Arm Thickness: 4mm (3.5 in is size class 4)"),)),
    # 5-inch
    CommercialFrame(
        name="GEPRC GEP-MK5 O4 Pro Wide X", vendor="GEPRC", prop_size_in=5, mass_kg=165.1 * G_TO_KG,
        wheelbase_mm=225.0, arm_thickness_mm=5.0,
        sources=(_source("https://geprc.com/product/gep-mk5-o4-pro-wide-x-frame/", FRAME_FIGURES,
                         "Recommended Prop：5-inch | Weight: 165.1g ± 10g | Wheelbase: 225mm | "
                         "Arm Thickness: 5.0mm"),)),
    CommercialFrame(
        name="FlyFishRC Volador II VX5 O4", vendor="FlyFishRC", prop_size_in=5, mass_kg=177.4 * G_TO_KG,
        wheelbase_mm=225.0, arm_thickness_mm=6.0,
        sources=(_source("https://www.flyfishrc.com/en/product/Volador-II-VX5-O4-FPV-Freestyle-T700-Frame-Kit",
                         FRAME_FIGURES, "Propeller size: 5~5.1 inch | Weight: 177.4g(with TPU parts) | "
                                        "Total Dimensions:177mm*165mm Wheelbase:225mm | Arm Thickness: 6mm"),)),
    CommercialFrame(
        name="iFlight TITAN X5", vendor="iFlight", prop_size_in=5, mass_kg=238.0 * G_TO_KG, wheelbase_mm=220.0,
        arm_thickness_mm=6.0,
        sources=(_source(IFLIGHT_TITAN_X5_FRAME_URL, FRAME_FIGURES,
                         "The TITAN X5 is a 5-inch Squashed X freestyle frame ... | Weight: 238g±5g | "
                         "Frame wheelbase: 220mm | Arm Thickness: 6mm"),)),
    # 6-inch
    CommercialFrame(
        name="FlyFishRC Volador II VX6 O4 Pro", vendor="FlyFishRC", prop_size_in=6, mass_kg=188.2 * G_TO_KG,
        wheelbase_mm=268.0, arm_thickness_mm=6.0,
        sources=(_source("https://www.flyfishrc.com/en/product/Volador-II-VX6-O4-Pro-FPV-Freestyle-T700-Frame-Kit",
                         FRAME_FIGURES, "Propeller size: 6~6.1 inch | Weight: 188.2g(with TPU parts) | "
                                        "Total Dimensions:209mm*159mm Wheelbase:268mm | Arm Thickness: 6mm"),)),
    CommercialFrame(
        name="GEPRC GEP-Vapor-D6", vendor="GEPRC", prop_size_in=6, mass_kg=203.8 * G_TO_KG, wheelbase_mm=274.6,
        arm_thickness_mm=5.0,
        sources=(_source("https://geprc.com/product/gep-vapor-d6-frame/", FRAME_FIGURES,
                         "Recommended Propeller: 6-inch | Weight: 203.8g ±2g | Wheelbase: 274.6mm | "
                         "Arm Thickness: 5.0mm"),)),
    # 7-inch
    CommercialFrame(
        name="GEPRC GEP-Mark2-7", vendor="GEPRC", prop_size_in=7, mass_kg=138.0 * G_TO_KG, wheelbase_mm=300.0,
        arm_thickness_mm=4.0,
        sources=(_source("https://geprc.com/product/geprc-gep-mark2-7-frame/", FRAME_FIGURES,
                         "Props Size: 7inch | Propeller：7inch | Weight：136~138g (upper end taken) | "
                         "Wheelbase：300mm | Arms board:4mm"),)),
    CommercialFrame(
        name="GEPRC GEP-MOZ7", vendor="GEPRC", prop_size_in=7, mass_kg=310.0 * G_TO_KG, wheelbase_mm=320.0,
        arm_thickness_mm=6.0,
        sources=(_source("https://geprc.com/product/gep-moz7-frame/", FRAME_FIGURES,
                         # FR-12: a stated range takes the class of its smallest prop (7 in -> class 7)
                         "Propeller: 7-7.5 inches | Weight: 310.0g (without battery) | Wheelbase: 320mm | "
                         "Arm plate: 6.0mm"),)),
)

COMMERCIAL_BUILDS: Final[tuple[CommercialBuild, ...]] = (
    # 4-inch class (3.5 in propellers)
    CommercialBuild(
        name="iFlight TITAN X3 O4 6S HD", vendor="iFlight", category="freestyle", prop_size_in=4,
        all_up_weight_kg=493.0 * G_TO_KG, pack_name="6S 1050mAh",
        sources=(_source("https://shop.iflight.com/TITAN-X3-O4-6S-HD-Pro4043", BUILD_FIGURES,
                         "Freestyle Series | Prop: HQProp T3.5x3.5x3 propellers | 3.5-Inch Compact Frame | "
                         "Takeoff Weight: Approx. 493g±5g (incl. 6S 1050mAh)"),)),
    # 5-inch
    CommercialBuild(
        name="iFlight Nazgul ECO XL5 V1.1 6S", vendor="iFlight", category="freestyle", prop_size_in=5,
        all_up_weight_kg=652.0 * G_TO_KG, pack_name="6S 1400mAh",
        sources=(_source("https://shop.iflight.com/Nazgul-XL5-ECO-6S-Pro2193", BUILD_FIGURES,
                         "Introducing Nazgul ECO XL5 - the 5-inch standard Freestyle drone ... | "
                         "Takeoff Weight: Approx. 652g (With 6S 1400mAh battery)"),)),
    CommercialBuild(
        name="iFlight Nazgul ECO DC5 O4 6S HD", vendor="iFlight", category="freestyle", prop_size_in=5,
        all_up_weight_kg=675.0 * G_TO_KG, pack_name="6S 1480mAh",
        sources=(_source("https://shop.iflight.com/Nazgul-DC5-ECO-6S-O4-HD-Pro2263", BUILD_FIGURES,
                         "Nazgul ECO DC5 – a 5-inch freestyle drone ... | "
                         "Takeoff Weight: Approx. 675g±5g (With 6S 1480mAh battery)"),)),
    CommercialBuild(
        name="iFlight Nazgul Evoque F5 V3 O4 6S HD", vendor="iFlight", category="freestyle", prop_size_in=5,
        all_up_weight_kg=736.0 * G_TO_KG, pack_name="1480mAh",
        sources=(_source("https://shop.iflight.com/Nazgul-Evoque-F5-V3-O4-6S-HD-Pro2397",
                         ("prop_size_in", "all_up_weight_kg", "pack_name"),
                         "5 inch Propeller(Pairs) | Takeoff Weight: Approx. 736±5g (With 1480mAh Battery)"),
                 _source(IFLIGHT_FREESTYLE_SERIES_URL, ("category",),
                         "Freestyle Series (listing): Nazgul Evoque F5 V3 O4 6S HD"))),
    CommercialBuild(
        name="iFlight TITAN X5 O4 6S HD", vendor="iFlight", category="freestyle", prop_size_in=5,
        all_up_weight_kg=786.0 * G_TO_KG, pack_name="6S 1550mAh",
        sources=(_source("https://shop.iflight.com/TITAN-X5-O4-6S-HD-Pro4045",
                         ("category", "all_up_weight_kg", "pack_name"),
                         "Freestyle Series | ... agile Freestyle handling ... | "
                         "Takeoff Weight: Approx. 786g±5g (incl. 6S 1550mAh)"),
                 _source(IFLIGHT_TITAN_X5_FRAME_URL, ("prop_size_in",),
                         "The TITAN X5 is a 5-inch Squashed X freestyle frame ..."))),
    CommercialBuild(
        name="iFlight Nazgul ECO DC5 6S WTFPV", vendor="iFlight", category="freestyle", prop_size_in=5,
        all_up_weight_kg=643.0 * G_TO_KG, pack_name="6S 1480mAh",
        sources=(_source("https://shop.iflight.com/Nazgul-DC5-ECO-WTFPV-Pro2328",
                         ("prop_size_in", "all_up_weight_kg", "pack_name"),
                         "Nazgul ECO DC5 – a 5-inch freestyle drone ... | "
                         "Takeoff Weight: Approx. 643±5g (With 6S 1480mAh battery)"),
                 _source(IFLIGHT_FREESTYLE_SERIES_URL, ("category",),
                         "Freestyle Series (listing): Nazgul ECO DC5 6S WTFPV"))),
    CommercialBuild(
        name="iFlight Nazgul Evoque F5 V2 O4 6S HD", vendor="iFlight", category="freestyle", prop_size_in=5,
        all_up_weight_kg=695.0 * G_TO_KG, pack_name="1480mAh",
        sources=(_source("https://shop.iflight.com/Nazgul-Evoque-F5-V2-6S-O4-HD-Pro2260",
                         ("prop_size_in", "all_up_weight_kg", "pack_name"),
                         "5 inch Propeller | Takeoff Weight: Approx. 695±10g (With 1480mAh Battery) (page: Sold Out)"),
                 _source(IFLIGHT_FREESTYLE_SERIES_URL, ("category",),
                         "Freestyle Series (listing): Nazgul Evoque F5 V2 O4 6S HD"))),
    CommercialBuild(
        name="iFlight BOB46 O4 6S HD", vendor="iFlight", category="freestyle", prop_size_in=5,
        all_up_weight_kg=731.0 * G_TO_KG, pack_name="6S 1480mAh",
        sources=(_source("https://shop.iflight.com/BOB46-O4-Cinematic-6S-HD-Pro2276",
                         ("prop_size_in", "all_up_weight_kg", "pack_name"),
                         "GEMFAN 5136*3 Propeller | ... newest addition to its lineup in the 5inch category | "
                         "Takeoff Weight: Approx.731±5g (With 6S 1480mAh)"),
                 _source(IFLIGHT_FREESTYLE_SERIES_URL, ("category",),
                         "Freestyle Series (listing): BOB46 O4 6S HD"))),
    CommercialBuild(
        name="iFlight SH CineFlow 5 O4 6S HD", vendor="iFlight", category="freestyle", prop_size_in=5,
        all_up_weight_kg=741.0 * G_TO_KG, pack_name="6S 1400mAh",
        sources=(_source("https://shop.iflight.com/CineFlow5-6S-HD-Pro2264",
                         ("prop_size_in", "all_up_weight_kg", "pack_name"),
                         "the 5-inch cinematic freestyle CineFlow 5 | "
                         "Takeoff Weight: Approx. 741±5g (With 6S 1400mAh Battery) (page: Sold Out)"),
                 _source(IFLIGHT_FREESTYLE_SERIES_URL, ("category",),
                         "Freestyle Series (listing): SH CineFlow 5 O4 6S HD"))),
    # 6-inch
    CommercialBuild(
        name="iFlight BOB57 O4 Cinematic 6S HD", vendor="iFlight", category="freestyle", prop_size_in=6,
        all_up_weight_kg=795.0 * G_TO_KG, pack_name="6S 1480mAh",
        sources=(_source("https://shop.iflight.com/BOB57-Cinematic-6S-HD-",
                         ("prop_size_in", "all_up_weight_kg", "pack_name"),
                         "Prop: GEMFAN 6032-3 propellers | ... crafted this cinematic 6-inch drone ... | "
                         "Takeoff Weight: Approx.795±5g (With 6S 1480mAh)"),
                 _source(IFLIGHT_FREESTYLE_SERIES_URL, ("category",),
                         "Freestyle Series (listing): BOB57 O4 Cinematic 6S HD"))),
    CommercialBuild(
        name="iFlight Nazgul Evoque F6 V2 O4 6S HD", vendor="iFlight", category="freestyle", prop_size_in=6,
        all_up_weight_kg=710.0 * G_TO_KG, pack_name="6S 1480mAh",
        sources=(_source("https://shop.iflight.com/Nazgul-Evoque-F6-V2-6S-O4-HD-Pro2261",
                         ("prop_size_in", "all_up_weight_kg", "pack_name"),
                         "Our premier 6-inch pre-built drone ... | Prop: HQ 6x2.5x3 propellers | "
                         "Takeoff Weight: Approx.710±5g (With 6S 1480mAh)"),
                 _source(IFLIGHT_FREESTYLE_SERIES_URL, ("category",),
                         "Freestyle Series (listing): Nazgul Evoque F6 V2 O4 6S HD"))),
)

PRACTICE_DEFAULTS: Final[tuple[PracticeDefault, ...]] = (
    PracticeDefault(
        profile="freestyle", field="thrust_to_weight_min", value=5.0,
        sources=(_source(OSCAR_LIANG_MOTORS_URL, ("value",),
                         "Oscar Liang, 'How to Choose FPV Drone Motors' (published 2026-08-13, modified "
                         "2026-11-22): \"For freestyle flying, I recommend having at least a 5:1 ratio.\""),)),
    PracticeDefault(
        profile="scout", field="thrust_to_weight_min", value=3.0,
        sources=(_source(OSCAR_LIANG_MOTORS_URL, ("value",),
                         "Oscar Liang, 'How to Choose FPV Drone Motors' (published 2026-08-13, modified "
                         "2026-11-22): \"Even if you only plan to fly a slow and stable aerial photography rig, aim "
                         "for a thrust-to-weight ratio higher than 3:1 or even 4:1.\""),)),
)

# Declared gaps: prop sizes with no sourced frame / freestyle build, and (profile, field) keys with no sourced default.
# The reasons are in the research doc's "Not found" section.
SIZES_WITHOUT_FRAME: Final[frozenset[int]] = frozenset()
SIZES_WITHOUT_FREESTYLE_BUILDS: Final[frozenset[int]] = frozenset({3, 7})
MISSING_PRACTICE_DEFAULTS: Final[frozenset[tuple[str, str]]] = frozenset({("scout", "flight_time_min")})
