"""Where a flat pod's aircraft carries its control servos: each in its own surface, not in the avionics bay.

Sizing books all servos and small parts as one share of the take-off mass (`mass_model.SYSTEMS_FRACTION`), and the packer
puts that share in the bay. For the balance that is wrong at the tail, which stands a long way off: two servos there
move the balance point by about 0.01 of the mean chord. The whole share stays as it is; only its place changes. The
leads are routed to the servos already (`wiring`). A round pod's design is booked as before."""

from dataclasses import replace
from typing import Final, Sequence

from src.tools.aero_cad import mass_properties as mp
from src.tools.aero_cad.layout import AircraftLayout
from src.tools.aero_cad.nose_gear import SERVO_KG
from src.tools.electrical.placement import SYSTEMS_ITEM
from src.tools.electrical.wiring import servo_stations

LINKAGE_KG: Final[float] = 0.003
LINKAGE_BASIS: Final[str] = (
    "stand-in, 2026-12-24: a control horn, 15 cm of 1.5 mm steel wire (2 g) and two screws, beside each servo")
SERVO_PREFIX: Final[str] = "servo:"


def servo_items(layout: AircraftLayout, systems_kg: float) -> tuple[mp.MassItem, ...]:
    """The control servos with their linkages, never more than the share they come out of; none on a round pod. The
    servo that steers a nose wheel is a part of its own (`nose_gear`)."""
    if layout.pod.is_round:
        return ()
    stations = servo_stations(layout)
    each = min(SERVO_KG + LINKAGE_KG, systems_kg / max(len(stations), 1))
    return tuple(mp.point_item(f"{SERVO_PREFIX}{name}", each, at) for name, at in stations.items()) if each > 0.0 else ()


def with_servos(items: Sequence[mp.MassItem], layout: AircraftLayout) -> tuple[mp.MassItem, ...]:
    """What the bay carries for the systems and the wiring, with the servos taken out of it to where they sit."""
    booked = next((item.mass_kg for item in items if item.name == SYSTEMS_ITEM), 0.0)
    servos = servo_items(layout, booked)
    if not servos:
        return tuple(items)
    share = 1.0 - sum(item.mass_kg for item in servos) / booked
    left = [replace(item, mass_kg=share * item.mass_kg,
                    inertia_kgm2=tuple(tuple(share * v for v in row) for row in item.inertia_kgm2))
            if item.name == SYSTEMS_ITEM else item for item in items]
    return (*(item for item in left if item.mass_kg > 1e-9), *servos)
