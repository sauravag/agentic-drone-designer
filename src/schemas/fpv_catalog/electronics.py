"""Researched FPV electronics and ground kit (Task 7); every row and gap is recorded in
`docs/research/2026-12-03-fpv-electronics.md`.

Figures come from the maker's own page or manual, and each flight controller also cites its ArduPilot board page for
`ardupilot_board` (spec §6: only boards with an official ArduPilot build). Notes hold the maker's text as a literal
string; table text joined into one line is labelled "transcribed from" (review I2). Where page and ArduPilot differ,
the conservative figure is taken and both are quoted. A DC draw is set only where the maker publishes a current at a
stated voltage; it is that product (V x I), the largest the maker lists. Everything else stays None.
"""

from typing import Final

from src.schemas.fpv_catalog.sourcing import quoted_source
from src.schemas.fpv_components import (FpvAntenna, FpvCamera, FpvFlightController, FpvGoggles, FpvGps, FpvReceiver,
                                        FpvVtx)
from src.units import G_TO_KG

MILLIAMP_TO_AMP: Final[float] = 1e-3
PAGE_TABLE: Final[str] = "transcribed from the product page spec table: "
# Holybro prints its M10 GPS specs as an M10-versus-M9N comparison table; only the M10 column is transcribed.
HOLYBRO_M10_COLUMN: Final[str] = "transcribed from the M10 column of the product page M10/M9N spec table: "
PAGE_SPECS: Final[str] = "transcribed from the product page specification list: "
ARDUPILOT_PAGE: Final[str] = "transcribed from the ArduPilot board page: "
MMCX: Final[str] = "MMCX"
ARDUPILOT_DOCS: Final[str] = "https://ardupilot.org/copter/docs/"

# Figures each kind of source backs.
FC_MAKER_FIGURES: Final[tuple[str, ...]] = ("mass_kg", "cells_min", "cells_max", "mount_pattern", "mcu")
FC_ARDUPILOT_FIGURES: Final[tuple[str, ...]] = ("ardupilot_board", "has_analog_osd")
GPS_FIGURES: Final[tuple[str, ...]] = ("mass_kg", "gnss", "has_compass")
RX_FIGURES: Final[tuple[str, ...]] = ("mass_kg", "band", "protocol")
CAMERA_FIGURES: Final[tuple[str, ...]] = ("mass_kg", "size_class", "power_w")
VTX_FIGURES: Final[tuple[str, ...]] = ("mass_kg", "power_levels_mw", "antenna_connector", "mount_pattern")
ANTENNA_FIGURES: Final[tuple[str, ...]] = ("mass_kg", "connector")
GOGGLES_FIGURES: Final[tuple[str, ...]] = ("mass_kg", "receiver")


def dc_power_w(volts: float, milliamps: float) -> float:
    """The DC power a maker's "<I>mA@<V>V" current figure implies."""
    return volts * milliamps * MILLIAMP_TO_AMP


SPEEDYBEE: Final[str] = "SpeedyBee"
HOLYBRO: Final[str] = "Holybro"
SPEEDYBEE_F405_V4_URL: Final[str] = "https://www.speedybee.com/speedybee-f405-v4-bls-55a-30x30-fc-esc-stack/"
SPEEDYBEE_F405_MINI_URL: Final[str] = "https://www.speedybee.com/speedybee-f405-mini-bls-35a-20x20-stack/"

FPV_FLIGHT_CONTROLLERS: Final[tuple[FpvFlightController, ...]] = (
    FpvFlightController(
        name="SpeedyBee F405 V4 30x30 Flight Controller", vendor=SPEEDYBEE, mcu="F405",
        ardupilot_board="speedybeef4v4", mount_pattern="30.5x30.5", has_analog_osd=True, cells_min=3, cells_max=6,
        mass_kg=10.5 * G_TO_KG,
        sources=(quoted_source(SPEEDYBEE_F405_V4_URL, FC_MAKER_FIGURES,
                               PAGE_TABLE + "Product Name | SpeedyBee F405 V4 30x30 Flight Controller | MCU | "
                               "STM32F405 | OSD Chip | AT7456E chip | Power Input | 3S - 6S Lipo(Through G, BAT "
                               "pins/pads from the 8-pin connector or 8-pads on the bottom side) | Mounting | 30.5 x "
                               "30.5mm( 4mm hole diameter) | Weight | 10.5g"),
                 quoted_source(f"{ARDUPILOT_DOCS}common-speedybeef4-v3.html", FC_ARDUPILOT_FIGURES,
                               ARDUPILOT_PAGE + "Firmware for this board can be found here in sub-folders labeled "
                               "“speedybeef4v3” or “speedybeef4v4”. | The SpeedyBee F405 v3 has an on-board OSD "
                               "using OSD_TYPE = 1 (MAX7456 driver). | 9.6g"))),
    FpvFlightController(
        name="SpeedyBee F405 Mini 20x20 Flight Controller", vendor=SPEEDYBEE, mcu="F405",
        ardupilot_board="SpeedyBeeF405Mini", mount_pattern="20x20", has_analog_osd=True, cells_min=3, cells_max=6,
        mass_kg=9.6 * G_TO_KG,
        sources=(quoted_source(SPEEDYBEE_F405_MINI_URL, FC_MAKER_FIGURES,
                               PAGE_TABLE + "ProductName | SpeedyBee F405 Mini Flight Controller | MCU | STM32F405 "
                               "| OSD Chip | AT7456E chip | Power Input | 3-6S LiPo. The flight controller is powered "
                               "through the G, V wires of the 8pin harness or G, V pads from the bottom side of the "
                               "flight controller. | Mounting | 20 x 20mm 3.5mm hole diameter ，Compatible with M2 "
                               "and M3 screws/Silicone grommets. | Weight | 9.6g"),
                 quoted_source(f"{ARDUPILOT_DOCS}common-speedybeef405-mini.html", FC_ARDUPILOT_FIGURES,
                               ARDUPILOT_PAGE + "Firmware for this board can be found here in sub-folders labeled "
                               "“SpeedyBeeF405Mini”. | The SpeedyBeeF405-Mini supports using its internal OSD using "
                               "OSD_TYPE 1 (MAX7456 driver)."))),
    FpvFlightController(
        name="Holybro Kakute H7 V2", vendor=HOLYBRO, mcu="H743", ardupilot_board="KakuteH7v2",
        mount_pattern="30.5x30.5", has_analog_osd=True, cells_min=3, cells_max=8, mass_kg=8.0 * G_TO_KG,
        sources=(quoted_source("https://docs.holybro.com/fpv-flight-controller/kakute-h7-v2/overview",
                               FC_MAKER_FIGURES,
                               PAGE_SPECS + "MCU - STM32H743 32-bit processor running at 480 MHz | OSD - AT7456E | "
                               "Battery input voltage: 3S-8S | Mounting - 30.5 x 30.5mm/Φ4mm hole with Φ3mm "
                               "Grommets | Weight - 8g"),
                 quoted_source(f"{ARDUPILOT_DOCS}common-holybro-kakuteh7-v2.html", FC_ARDUPILOT_FIGURES,
                               ARDUPILOT_PAGE + "Firmware for this board can be found here in sub-folders labeled "
                               "“KakuteH7v2”. | The KakuteH7 supports OSD using OSD_TYPE 1 (MAX7456 driver). | 2S - "
                               "8S Lipo input voltage with voltage monitoring"))),
    FpvFlightController(
        name="Holybro Kakute H7 Mini v1.5", vendor=HOLYBRO, mcu="H743", ardupilot_board="KakuteH7Mini",
        mount_pattern="20x20", has_analog_osd=True, cells_min=2, cells_max=6, mass_kg=5.5 * G_TO_KG,
        sources=(quoted_source("https://docs.holybro.com/fpv-flight-controller/kakute-h7-mini/overview",
                               FC_MAKER_FIGURES,
                               PAGE_SPECS + "MCU - STM32H743 32-bit processor running at 480 MHz | ICM-42699-P "
                               "(v1.5) | OSD - AT7456E | Battery input voltage: 2S-6S | Mounting - 20 x 20mm, Φ3.6mm "
                               "hole with M3 & M2 Grommets | Weight – 5.5g"),
                 quoted_source(f"{ARDUPILOT_DOCS}common-holybro-kakuteh7mini.html", FC_ARDUPILOT_FIGURES,
                               ARDUPILOT_PAGE + "Firmware for this board can be found here in sub-folders labeled "
                               "“KakuteH7Mini” (v1.1 & v1.5) and “KakuteH7Mini-Nand” (v1.3). | The KakuteH7 Mini "
                               "supports OSD using OSD_TYPE 1 (MAX7456 driver)."))),
)

FPV_GPS_UNITS: Final[tuple[FpvGps, ...]] = (
    FpvGps(
        name="Holybro Micro M10 GPS (w/o case)", vendor=HOLYBRO, gnss="u-blox M10", has_compass=True,
        mass_kg=14.0 * G_TO_KG,
        sources=(quoted_source("https://holybro.com/products/micro-m10-gps", GPS_FIGURES,
                               HOLYBRO_M10_COLUMN + "Holybro Micro M10 GPS | GNSS Receiver | Ublox M10 | "
                               "Compass | IST8310 or IST8308 | Power consumption | Less than 200mA @ 5V | Weight | "
                               "- 14g (w/o Case) - 16g (With Case)"),)),
    FpvGps(
        name="Holybro M10 GPS", vendor=HOLYBRO, gnss="u-blox M10", has_compass=True, mass_kg=32.0 * G_TO_KG,
        sources=(quoted_source("https://holybro.com/products/m10-gps", GPS_FIGURES,
                               HOLYBRO_M10_COLUMN + "Holybro M10 GPS | GNSS Receiver | Ublox M10 | Compass | "
                               "IST8310 or IST8308 | Power consumption | Less than 200mA @ 5V | Dimension | "
                               "φ50 x14.4 mm | Weight | 32g"),)),
)

RADIOMASTER: Final[str] = "RadioMaster"
FPV_RECEIVERS: Final[tuple[FpvReceiver, ...]] = (
    FpvReceiver(
        name="RadioMaster RP1 V2 ExpressLRS 2.4GHz Nano Receiver", vendor=RADIOMASTER, protocol="ELRS",
        band="2.4 GHz", mass_kg=2.2 * G_TO_KG,
        sources=(quoted_source("https://radiomasterrc.com/products/rp1-expresslrs-2-4ghz-nano-receiver",
                               RX_FIGURES,
                               PAGE_SPECS + "Item: RP1 Nano ExpressLRS 2.4ghz Receiver | Frequency Range: 2.404 - "
                               "2.479 Ghz | Working voltage: 5v | Weight: 2.2g (Including antenna) | Bus interface: "
                               "CRSF"),)),
    FpvReceiver(
        name="RadioMaster RP2 V2 ExpressLRS 2.4GHz Nano Receiver", vendor=RADIOMASTER, protocol="ELRS",
        band="2.4 GHz", mass_kg=0.55 * G_TO_KG,
        sources=(quoted_source("https://radiomasterrc.com/products/rp2-expresslrs-2-4ghz-nano-receiver",
                               RX_FIGURES,
                               PAGE_SPECS + "Item: RP2 Nano ExpressLRS 2.4ghz Receiver | Antenna: On Board SMT "
                               "Antenna | Frequency Range: 2.404 - 2.479 Ghz | Working voltage: 5v | Weight: 0.55g "
                               "(On Board antenna)"),)),
    FpvReceiver(
        name="RadioMaster RP3 V2 ExpressLRS 2.4GHz Diversity Receiver", vendor=RADIOMASTER, protocol="ELRS",
        band="2.4 GHz", mass_kg=4.6 * G_TO_KG,
        sources=(quoted_source("https://radiomasterrc.com/products/rp3-expresslrs-2-4ghz-nano-receiver",
                               RX_FIGURES,
                               PAGE_SPECS + "Item: RP3 Diversity Receiver | Antenna: 65mm 2.4ghz T Antenna x 2 | "
                               "Frequency Range: 2.404 - 2.479 Ghz | Working voltage: DC 5V | Weight: 4.6g "
                               "(Including two antenna) | Bus interface: CRSF"),)),
)

RUNCAM: Final[str] = "RunCam"
MICRO_19MM: Final[str] = "19x19 mm"
FPV_CAMERAS: Final[tuple[FpvCamera, ...]] = (
    FpvCamera(
        name="RunCam Phoenix 2", vendor=RUNCAM, size_class=MICRO_19MM, mass_kg=9.0 * G_TO_KG,
        power_w=max(dc_power_w(5.0, 200.0), dc_power_w(12.0, 85.0)),
        sources=(quoted_source("https://runcam.com/products/runcam-phoenix-2", CAMERA_FIGURES,
                               PAGE_TABLE + "Product Name | RunCam Phoenix 2 | Power Input | DC 5–36V | Current | "
                               "200mA@5V; 85mA@12V | Weight | 9g | Dimensions | 19mm*19mm*19mm"),)),
    FpvCamera(
        name="RunCam Phoenix 2 Special Edition", vendor=RUNCAM, size_class=MICRO_19MM, mass_kg=8.6 * G_TO_KG,
        power_w=max(dc_power_w(5.0, 200.0), dc_power_w(12.0, 80.0)),
        sources=(quoted_source("https://runcam.com/products/runcam-phoenix-2-special-edition", CAMERA_FIGURES,
                               PAGE_TABLE + "Product Name | RunCam Phoenix 2 Special Edition | Power Input | DC 5–36V "
                               "| Current | 200mA@5V; 80mA@12V | Weight | 8.6g | Dimensions | 19×19×22mm"),)),
    FpvCamera(
        name="CaddxFPV Ratel Pro Analog Camera", vendor="CaddxFPV", size_class=MICRO_19MM, mass_kg=9.5 * G_TO_KG,
        sources=(quoted_source("https://www.caddxfpv.com/products/caddxfpv-ratel-pro-analog-camera",
                               ("mass_kg", "size_class"),
                               PAGE_TABLE + "Model | Ratel PRO | Dimensions | 19mm*19mm*27mm | Wide Power Input | DC "
                               "4.5-27V | Weight | 9.5g"),)),
)

HGLRC: Final[str] = "HGLRC"
FPV_VTXS: Final[tuple[FpvVtx, ...]] = (
    FpvVtx(
        name="SpeedyBee TX ULTRA", vendor=SPEEDYBEE, power_levels_mw=(25, 200, 800),
        max_level_power_w=dc_power_w(12.0, 560.0), antenna_connector=MMCX, mount_pattern="20x20",
        mass_kg=7.0 * G_TO_KG,
        sources=(quoted_source("https://www.speedybee.com/speedybee-tx-ultra/",
                               (*VTX_FIGURES, "max_level_power_w"),
                               PAGE_TABLE + "Model | SpeedyBee TX ULTRA | Output Power | PIT / 25mW / 200mW / 800mW / "
                               "Max mW | Working Current | 12V @ 90~560mA | Voltage in | 7-28V (6S) | Antenna "
                               "Connector | MMCX | Weight | 7g (without antenna) | PCB Size | 29mm*28mm*6mm @ 20*20mm "
                               "M2 holes"),)),
    FpvVtx(
        name="HGLRC Zeus 5.8G 2.5W VTX", vendor=HGLRC, power_levels_mw=(25, 200, 800, 1600, 2500),
        antenna_connector=MMCX, mount_pattern="30.5x30.5", mass_kg=19.6 * G_TO_KG,
        sources=(quoted_source(
            "https://www.hglrc.com/products/hglrc-zeus-vtx-2-5w-high-power-5-8g-image-transmission-adjustable-power-"
            "aerial-photography-travel-fpv", VTX_FIGURES,
            PAGE_SPECS + "Support voltage: DC 7-26V (2-6S) | Antenna interface: MMCX | Output power: "
            "PIT/25/200/800/1600mW/2500mW | Installation hole position: 30.5*30.5*M3 | Weight: 19.6g"),)),
    FpvVtx(
        name="HGLRC 5.8G VTX PRO 1.6W", vendor=HGLRC, power_levels_mw=(25, 400, 800, 1600), antenna_connector=MMCX,
        mount_pattern="20x20", mass_kg=13.0 * G_TO_KG,
        sources=(quoted_source("https://www.hglrc.com/products/5-8g-vtx-pro-1-6w-for-fpv-racing-drone", VTX_FIGURES,
                               PAGE_SPECS + "Model：5.8G VTX PRO 1.6W | Input voltage：DC 6-26V | Antenna "
                               "interface：MMCX | Output power：PIT/25/400/800/1.6W | Installing Hole：20X20.M2 | "
                               "Weight：13g"),)),
    FpvVtx(
        name="Holybro Atlatl HV V2", vendor=HOLYBRO, power_levels_mw=(25, 200, 500, 800), antenna_connector=MMCX,
        mount_pattern="30.5x30.5", mass_kg=9.3 * G_TO_KG,
        sources=(quoted_source("https://holybro.com/products/atlatl-hv-v2", VTX_FIGURES,
                               PAGE_SPECS + "Output Power: 0.5 mW (pit mode), 25 mW, 200 mW, 500 mW, 800 mW | Antenna "
                               "Connector: MMCX | Input Voltage: 7 to 28 volts (2-6S LiPo) with absolute maximum 42 "
                               "volts | Mounting Holes: Standard 30.5mm square to center of holes | Weight: 9.3g"),)),
)

FPV_ANTENNAS: Final[tuple[FpvAntenna, ...]] = (
    FpvAntenna(
        name="HGLRC 80mm 5.8G MMCX Linear 2dBi Antenna", vendor=HGLRC, connector=MMCX, mass_kg=1.4 * G_TO_KG,
        sources=(quoted_source(
            "https://www.hglrc.com/products/80mm-5-8g-mmcx-j-linear-2dbi-fpv-omni-directional-antenna-for-rc-drone",
            ANTENNA_FIGURES,
            PAGE_SPECS + "80mm 5.8G MMCX-J Linear 2dBi FPV Omni Directional Antenna For RC Drone | Connector : "
            "MMCX-J | Length : 80mm | Weight : 1.4g"),)),
    FpvAntenna(
        name="HGLRC 5.8G ANGLE MMCX Linear 2dBi Antenna", vendor=HGLRC, connector=MMCX, mass_kg=2.1 * G_TO_KG,
        sources=(quoted_source(
            "https://www.hglrc.com/products/hglrc-5-8g-angle-mmcx-linear-2dbi-omni-directional-antenna-for-rc-drone",
            ANTENNA_FIGURES,
            PAGE_SPECS + "Connector : MMCX | Cable : RG178 | Weight : 2.1g | Length : 78mm | Gain : 2dBi"),)),
    FpvAntenna(
        name="RunCam 5.8 GHz Antenna (MMCX-L)", vendor=RUNCAM, connector=MMCX, mass_kg=3.0 * G_TO_KG,
        sources=(quoted_source("https://runcam.com/products/runcam-5-8-ghz-antenna", ANTENNA_FIGURES,
                               "transcribed from the product page specification table (og:description, columns "
                               "MMCX-L then IPEX): Specifications Product Name RunCam 5.8 GHz Antenna Frequency Range "
                               "5.5-6.0 GHz get 2.8dBi Axial ratio <1.0 Connector MMCX-L IPEX aspect 11*82mm "
                               "11*100mm net weight 3g 1.5g polarization LHCP"),)),
)

SKYZONE: Final[str] = "Skyzone"
FPV_GOGGLES: Final[tuple[FpvGoggles, ...]] = (
    FpvGoggles(
        name="Skyzone Cobra X V4 5.8G (48CH)", vendor=SKYZONE, receiver="5.8 GHz 48CH SteadyView",
        mass_kg=332.0 * G_TO_KG,
        sources=(quoted_source(
            "https://www.skyzonefpv.com/products/skyzone-cobra-x-v4-fpv-lcd-screen-analog-goggles-with-steadyview-"
            "receiver-dvr-head-tracker", GOGGLES_FIGURES,
            PAGE_SPECS + "Model: Cobra X | Screen: LCD | Resolution: 1280X720 | Receiver: 5.8Ghz 48CH SteadyView "
            "Receiver | Weight: 332g"),)),
    FpvGoggles(
        name="Skyzone SKY04X PRO", vendor=SKYZONE, receiver="5.8 GHz 48CH SteadyView V3.3", mass_kg=267.0 * G_TO_KG,
        sources=(quoted_source("https://www.skyzonefpv.com/products/sky04x-pro", GOGGLES_FIGURES,
                               PAGE_SPECS + "Screen: OLED | Resolution: 1920*1080 | Receiver: 5.8Ghz 48CH V3.3 "
                               "Steadyview Receiver | Weight: 267g | Package Included: ... 1x Steadyview V3.3 Receiver "
                               "Module ... 2x 5.8GHz 2dB antennas"),
                 # Review M1: the maker's 267 g is the bare goggle. A review gives 340 g as shipped (module and
                 # antennas); it is not a maker source, so the maker's figure stays and the shortfall is recorded.
                 quoted_source("https://oscarliang.com/skyzone-sky04x-pro/", ("mass_kg",),
                               "Weight: 267g (without module and antenna), 340g with module and antennas"))),
    FpvGoggles(
        name="Skyzone SKY04L", vendor=SKYZONE, receiver="5.8 GHz 48CH SteadyView V3.3", mass_kg=267.0 * G_TO_KG,
        sources=(quoted_source("https://www.skyzonefpv.com/products/sky04l", GOGGLES_FIGURES,
                               PAGE_SPECS + "Screen: LCOS | Resolution: 1280X960 | Receiver: 5.8Ghz 48CH V3.3 "
                               "Steadyview Receiver | Weight: 267g"),)),
    FpvGoggles(
        name="BETAFPV VR04 FPV Goggles", vendor="BETAFPV", receiver="5.8 GHz 48CH", mass_kg=425.0 * G_TO_KG,
        sources=(quoted_source("https://betafpv.com/products/vr04-fpv-goggles", GOGGLES_FIGURES,
                               PAGE_SPECS + "Size: 168.8x182.1x98.5mm | Weight: 425g±10g | Supported Channel: 48CH | "
                               "Antenna Port: RP-SMA; page text: The VR04 FPV Goggles support 5.8G and 48 "
                               "channels."),)),
)

# role -> why fewer than the required options were found (searches recorded in the research doc's Gaps section).
ELECTRONICS_GAPS: Final[dict[str, str]] = {
    "gps": ("2 options (Holybro Micro M10, Holybro M10). Ruling FR-18: HGLRC M100 PRO prints 'B101 (10th generation "
            "chip)', never u-blox M10, so it is not counted. Matek M10Q-5883 and Foxeer M10Q-120/180/250 maker pages "
            "refuse automated readers; HGLRC M100-5883 prints its spec only as images; HGLRC M100_MINI has no "
            "compass; GEPRC (HTTP 520) and Flywoo (Cloudflare) stores refused the reads."),
}
