"""Researched FPV battery packs (Task 6); every row is recorded in `docs/research/2026-12-03-fpv-propulsion.md`.

LiPo packs as sold (spec §10.7): cells, capacity, datasheet mass, continuous C-rating and connector, from the maker's
own store (CNHL, chinahobbyline.com). Mass is the page's "Approx Weight(±5g)"; `continuous_c` is the "Continual" /
"Continuous" discharge rate; `burst_c` is the "Burst" rate where the page gives one (ruling FR-30);
`nominal_voltage_v` is the page's pack voltage. No CNHL page quoted here states how long the burst rate may be held,
so `burst_duration_s` stays None on every row and the burst rating is not used by the evaluation (FR-30).
"""

from typing import Final, Optional

from src.schemas.fpv_catalog.sourcing import quoted_source
from src.schemas.fpv_components import FpvPack
from src.units import G_TO_KG

CNHL: Final[str] = "CNHL"
CNHL_URL: Final[str] = "https://chinahobbyline.com/products/"
TRANSCRIBED: Final[str] = "transcribed from the CNHL product title and specification list:"
PACK_FIGURES: Final[tuple[str, ...]] = ("chemistry", "series", "capacity_mah", "continuous_c", "nominal_voltage_v",
                                        "mass_kg", "connector")
BURST_FIGURE: Final[str] = "burst_c"


def _cnhl(name: str, page: str, *, series: int, capacity_mah: float, continuous_c: float, voltage_v: float,
          mass_g: float, connector: str, quote: str, burst_c: Optional[float] = None) -> FpvPack:
    """A CNHL LiPo pack from its product page's specification list (`burst_c` only where the page gives one)."""
    figures: tuple[str, ...] = PACK_FIGURES if burst_c is None else PACK_FIGURES + (BURST_FIGURE,)
    return FpvPack(
        name=name, vendor=CNHL, chemistry="lipo", series=series, capacity_mah=capacity_mah,
        continuous_c=continuous_c, burst_c=burst_c, nominal_voltage_v=voltage_v, mass_kg=mass_g * G_TO_KG,
        connector=connector, sources=(quoted_source(f"{CNHL_URL}{page}", figures, f"{TRANSCRIBED} {quote}"),))


FPV_PACKS: Final[tuple[FpvPack, ...]] = (
    _cnhl("CNHL MiniStar 1300mAh 4S 120C", "cnhl-ministar-series-1300mah-14-8v-4s-120c-lipo-battery-with-xt60-plug",
          series=4, capacity_mah=1300.0, continuous_c=120.0, burst_c=240.0,
          voltage_v=14.8, mass_g=152.0, connector="XT60",
          quote="CNHL MiniStar 1300mAh 14.8V 4S 120C Lipo Battery | Capacity: 1300mAh | Voltage: 14.8V / 4-Cell / "
                "4S2P | Discharge Rate: 120C Continual / 240C Burst | Approx Weight(±5g) : 152g | Output Connector: "
                "XT60"),
    _cnhl("CNHL MiniStar 650mAh 6S 70C", "cnhl-ministar-series-650mah-22-2v-6s-70c-lipo-battery-with-xt30-plug",
          series=6, capacity_mah=650.0, continuous_c=70.0, voltage_v=22.2, mass_g=125.0, connector="XT30U",
          quote="CNHL MiniStar 650mAh 22.2V 6S 70C Lipo Battery | Capacity: 650mAh | Voltage: 22.2V /6-Cell / 6S1P | "
                "Discharge Rate: 70C Continual | Approx Weight(±5g) : 125g | Output Connector: XT30U"),
    _cnhl("CNHL MiniStar 850mAh 6S 70C", "cnhl-ministar-series-850mah-22-2v-6s-70c-lipo-battery-with-xt60-plug",
          series=6, capacity_mah=850.0, continuous_c=70.0, burst_c=140.0,
          voltage_v=22.2, mass_g=153.0, connector="XT60",
          quote="CNHL MiniStar 850mAh 22.2V 6S 70C Lipo Battery | Capacity: 850mAh | Voltage: 22.2V / 6-Cell / 6S | "
                "Discharge Rate: 70C Continual / 140C Burst | Approx Weight(±5g) : 153g | Output Connector: XT60"),
    _cnhl("CNHL MiniStar 1300mAh 6S 120C", "cnhl-ministar-series-1300mah-22-2v-6s-120c-lipo-battery-with-xt60-plug",
          series=6, capacity_mah=1300.0, continuous_c=120.0, burst_c=240.0,
          voltage_v=22.2, mass_g=214.0, connector="XT60",
          quote="CNHL MiniStar 1300mAh 22.2V 6S 120C Lipo Battery | Capacity: 1300mAh | Voltage: 22.2V / 6-Cell / "
                "6S1P | Discharge Rate: 120C Continual / 240C Burst | Approx Weight(±5g) : 214g | Output Connector: "
                "XT60"),
    _cnhl("CNHL MiniStar 1500mAh 6S 120C", "cnhl-ministar-series-1500mah-22-2v-6s-120c-lipo-battery-with-xt60-plug",
          series=6, capacity_mah=1500.0, continuous_c=120.0, burst_c=240.0,
          voltage_v=22.2, mass_g=232.0, connector="XT60",
          quote="CNHL MiniStar 1500mAh 22.2V 6S 120C Lipo Battery | Capacity: 1500mAh | Voltage: 22.2V / 6-Cell / "
                "6S1P | Discharge Rate: 120C Continual / 240C Burst | Approx Weight(±5g) : 232g | Output Connector: "
                "XT60"),
    _cnhl("CNHL MiniStar 1800mAh 6S 120C", "cnhl-ministar-series-1800mah-22-2v-6s-120c-lipo-battery-with-xt60-plug",
          series=6, capacity_mah=1800.0, continuous_c=120.0, burst_c=240.0,
          voltage_v=22.2, mass_g=302.0, connector="XT60",
          quote="22.2V 6S 1800mAh LiPo 120C | Capacity: 1800mAh | Voltage: 22.2V / 6-Cell / 6S1P | Discharge Rate: "
                "120C Continuous / 240C Burst | Approx. Weight (±5g): 302g | Output Connector: XT60"),
    _cnhl("CNHL Black Series 2000mAh 6S 100C",
          "cnhl-black-series-2000mah-22-2v-6s-100c-lipo-battery-with-xt60-plug",
          series=6, capacity_mah=2000.0, continuous_c=100.0, burst_c=200.0,
          voltage_v=22.2, mass_g=346.0, connector="XT60",
          quote="CNHL Black Series 2000mAh 22.2V 6S 100C Lipo Battery | Capacity: 2000mAh | Voltage: 22.2V / 6-Cell "
                "/ 6S1P | Discharge Rate: 100C Continual / 200C Burst | Approx Weight(±5g) : 346g | Output "
                "Connector: XT60"),
    _cnhl("CNHL Black Series 2200mAh 6S 40C", "cnhl-black-series-2200mah-6s-22-2v-40c-lipo-battery-with-xt60-plug",
          series=6, capacity_mah=2200.0, continuous_c=40.0, burst_c=80.0,
          voltage_v=22.2, mass_g=372.0, connector="XT60",
          quote="CNHL Black Series 2200mAh 6S 22.2V 40C Lipo Battery | Capacity: 2200mAh | Voltage: 22.2V / 6-Cell / "
                "6S1P | Discharge Rate: 40C Continual / 80C Burst | Approx Weight(±5g) : 372g/each | Output "
                "Connector: XT60"),
)
