"""Whether a flat pod's tail boom holds its tail (SI), on the parts as cut (`tail_measure`).

No other pod cures a tail that is not held, so the kit is not ready to build and the pod search hands the reason on, as
for the boom's own mounts (`boom_end`)."""

import dataclasses
import math
from typing import Final, Optional, Sequence

from src.schemas.fabrication import FabricationSettings
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.fabrication import side_plate_tabs as tabs
from src.tools.fabrication.kit import Kit
from src.tools.fabrication.side_plate_tabs import TabCheck
from src.tools.fabrication.slider_mounts import MountReport
from src.tools.fabrication.tail_measure import tail_holds

FAULT: Final[str] = "Do not build or fly this kit: what holds its tail on the boom is too weak or loose"


def fault(found: Sequence[TabCheck], loose: Sequence[str] = ()) -> Optional[str]:
    """Why the boom does not hold the tail, in words for the build sheet; None when it does."""
    failing = sorted((check for check in found if not tabs.passes((check,))), key=lambda check: -check.ratio)
    said = [*loose, *(f"{check.name}, {check.ratio:.2f} times its limit in {check.case}" if math.isfinite(check.ratio)
                      else f"{check.name}: there is none" for check in failing)]
    return f"{FAULT}: {'; '.join(said)}" if said else None


def with_tail(kit: Kit, layout: AircraftLayout, settings: FabricationSettings) -> Kit:
    """A flat pod's `kit` with the report on its tail's hold; any other kit as it is."""
    if layout.pod.is_round or layout.tail_boom is None:
        return kit
    _, loose = tail_holds(kit, layout, settings)
    said = fault((), loose)
    return dataclasses.replace(kit, tail=MountReport((), (said,) if said is not None else ()))
