# BOM cost estimate: price research

## 1. Exact prices for named catalogue products

All pages read 2026-12-02 (WebFetch of the retailer page itself). Rows live in `data/prices/avionics.csv` and
`data/prices/payloads.csv`. Prices are retailer snapshots (no MSRP), excluding shipping and tax. Where a page shows an
ex-VAT price it is used. A "$" with no currency code on a US retailer is recorded as USD. Non-USD conversions use the
ECB euro reference rates of 2026-12-01 (1.0907 USD/EUR, 1.5550 CAD/EUR):
https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/index.en.html .
SIYI store pages show an unexplained "$0.00" beside the price; the listed price was used.

### GPS and flight controllers
| Product | Price | Retailer | Retrieved | Source URL |
|---|---|---|---|---|
| CubePilot Here4 | $267.59 (backorder) | RobotShop | 2026-12-02 | https://www.robotshop.com/products/here-4-multiband-rtk-gnss |
| CubePilot Cube Orange+ (ADS-B carrier) | $451.01 (backorder) | RobotShop | 2026-12-02 | https://www.robotshop.com/products/cube-orange-standard-set |
| ARK Electronics ARKV6X | $400.00 | ARK Electronics | 2026-12-02 | https://arkelectron.com/product/arkv6x/ |
| ARK Jetson PAB Carrier | $800.00 | ARK Electronics | 2026-12-02 | https://arkelectron.com/product/ark-jetson-pab-carrier/ |
| NVIDIA Jetson Orin NX 16 GB module | $1,199.99 (single unit) | Waveshare | 2026-12-02 | https://www.waveshare.com/jetson-orin-nx.htm?sku=24056 |

### Airspeed sensors
| Product | Price | Retailer | Retrieved | Source URL |
|---|---|---|---|---|
| Matek ASPD-4525 digital airspeed sensor | CAD 67.99 = $47.69 | RotorVillage | 2026-12-02 | https://rotorvillage.ca/matek-digital-airspeed-sensor-aspd-4525 |
| mRo I2C airspeed sensor MS4525DO with pitot (3DR store) | $175.99 ($149.99 + $26 pitot option) | 3DR store | 2026-12-02 | https://store.3dr.com/mro-i2c-airspeed-sensor-jst-gh-ms4525do/ |
| RMRC MS4525DO airspeed sensor board | $54.99 | ReadymadeRC | 2026-12-02 | https://www.readymaderc.com/products/details/86845-rmrc-digital-airspeed-sensor-for-pixhawk-ardupilot-inav-sensor-board-only |
| Holybro DLVR-L10D DroneCAN airspeed sensor | $103.00 (sold out) | NewBeeDrone | 2026-12-02 | https://newbeedrone.com/a/p/products/holybro-high-precision-dronecan-airspeed-sensor-dlvr |
| 3DR CAN Airspeed DLVR | $162.90 ($136.90 + $26 pitot option) | 3DR store | 2026-12-02 | https://store.3dr.com/mro-high-precision-can-airspeed-sensor-dlvr/ |
| CUAV SKYE 2 NANO DroneCAN airspeed sensor | EUR 129 ex VAT = $140.70 (EUR 156.10 incl. VAT) | HobbyDrone | 2026-12-02 | https://www.hobbydrone.cz/airspeed-sensor-cuav-skye-2-nano/ |

### Power modules and RC receivers
| Product | Price | Retailer | Retrieved | Source URL |
|---|---|---|---|---|
| ARK PAB power module | $100.00 | ARK Electronics | 2026-12-02 | https://arkelectron.com/product/ark-pab-power-module/ |
| Holybro PM06 V2-14S power module | $25.56 | ReadymadeRC | 2026-12-02 | https://www.readymaderc.com/products/details/86567-holybro-pm06-v2-power-module-14s-version |
| TBS Crossfire Nano RX | $24.95 (out of stock) | Team BlackSheep | 2026-12-02 | https://www.team-blacksheep.com/products/prod:crossfire_nano_rx |

### Payloads
| Product | Price | Retailer | Retrieved | Source URL |
|---|---|---|---|---|
| SIYI A8 mini | $259.44 | SIYI store | 2026-12-02 | https://shop.siyi.biz/products/siyi-a8-mini-gimbal-camera |
| SIYI ZT6 | $3,158.25 (sold out; "$" not named) | World Drone Market | 2026-12-02 | https://www.worldronemarket.com/product/siyi-zt6-mini-optical-pod-dual/ |
| SIYI ZT6 | EUR 2,779 ex VAT = $3,031.06 (sold out) | HobbyDrone | 2026-12-02 | https://www.hobbydrone.cz/fpv-hd-camera-siyi-zt6-mini-optical-pod-dual-sensor |
| SIYI ZR10 | $549.57 | SIYI store | 2026-12-02 | https://shop.siyi.biz/products/siyi-zr10-gimbal-camera |
| SIYI UniPod MT11 | $5,038.95 (listed as "Reebot Robotics UniPod MT11") | SIYI store | 2026-12-02 | https://shop.siyi.biz/products/reebot-robotics-unipod-mt11 |
| SIYI UniPod NV10 | $1,007.67 | SIYI store | 2026-12-02 | https://shop.siyi.biz/products/siyi-unipod-nv10-ai-night-vision-gimbal-camera-full-color-with-00001-lux-minimum-illumination-350m-nir-illuminator-100x-zoom-2000m-laser-rangefinder-built-in-ai-ip54-498g-vtol-uav-robotic-dogs-eo-nir-lrf |
| SIYI ZR30 | $1,221.45 | SIYI store | 2026-12-02 | https://shop.siyi.biz/products/zr30-4k-8mp-ultra-hd-180x-hybrid-30x-optical-gimbal-camera |
| SIYI ZT30 | $7,634.85 | SIYI store | 2026-12-02 | https://shop.siyi.biz/products/siyi-zt30 |

Note: the SIYI store prices are higher than the older figures in the payload catalogue (A8 mini ~$251, ZR10 ~$532,
ZR30 ~$1,181, ZT30 ~$7,000); the catalogue figures predate today's pages and no source was recorded for them.

### Quote only / not found
| Product | Result |
|---|---|
| CubePilot Here3 | price not found. Pages read: RobotShop "Here3+ GPS Module w/ iStand" ($267.59 US, CAD 364.50 CA) is the Here3+, a different product; the original-Here3 retailer pages (RobotShop `here3-with-istand` 404, IRLock/GetFPV 429/403) could not be read. |
| Matek DroneCAN DLVR-10 airspeed sensor | price not found: the retailer pages (RaceDayQuads, Wrekd 429; FlyingTech 403; OneDrone empty) could not be read. |
| CSKY GaN DroneCAN PMU (4S-14S) | price not found in USD: the maker page https://csky.space/gan_pmu_200 lists RUB 11,999 (pre-order, with an unlabeled "200"); no published RUB rate recorded, so not converted. |
| Happymodel ES900RX ExpressLRS | price not found: RaceDayQuads, Wrekd, FlyingRobot, BuzzFPV pages returned 429; GetFPV 403. |
| Doodle Labs Nano2, OEM, Mini Mesh Rider; Boost S-Band; Boost C-Band | quote only (vendor pages say contact sales; https://doodlelabs.com/product/mini-oem-smart-radio). A reseller figure ($1,450 Mini OEM) sits on a page that no longer exists (410) and was not used. Digi-Key/Mouser pages blocked (403 / timeout). |
| DTC BluSDR-6, -30, -90-UL, -90-R, -200 | quote only (https://codancomms.com/products/the-blusdr-family and EverythingRF direct requests to DTC; search found no price). |
| NextVision DragonEye2, X80, Starling, Starling-LRF, Stinger, NightHawk2, Swift, NightHawk2-V, NightHawk2-UZ, Raptor, Condor, Raven 2.5 | quote only, no public USD price found (the Raptor 360 at CAD 68,515 on infinitdrones.com is a different product, from a search snippet, not read). |
