"""The loads on a wheel on the ground, shared by the nose leg (`nose_loads`) and the main legs (`tools.main_leaf`);
here so that sizing reads them without the CAD kernel."""

from typing import Final

NOSE_WHEEL_VERTICAL: Final[float] = 2.25
NOSE_WHEEL_AFT: Final[float] = 0.8
NOSE_WHEEL_SIDE: Final[float] = 0.7
NOSE_WHEEL_BASIS: Final[str] = (
    "14 CFR 23.499, 1-1-11 edition (historical), read 2026-12-24 at "
    "https://www.govinfo.gov/content/pkg/CFR-2011-title14-vol1/pdf/CFR-2011-title14-vol1-sec23-499.pdf: at the axle "
    "2.25 times the static load on the wheel, and with it 0.8 of that aft, 0.4 of it forward (the aft push is taken "
    "either way) or 0.7 of it sideways")
LANDING_DRAG: Final[float] = 0.25
LANDING_DRAG_BASIS: Final[str] = (
    "14 CFR 23.479(b), 1-1-11 edition (historical), read 2026-12-24 (govinfo.gov, sec23-479): 'the drag loads may not "
    "be less than 25 percent of the maximum vertical ground reactions'. The least it allows; appendix D's spin-up is "
    "not worked out")
