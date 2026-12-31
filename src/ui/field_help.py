"""One tooltip per requirement input. Typical values are the ones the example missions use (src/ui/examples.py) or a
source constant (src/schemas/requirements.py); none is invented here."""
from typing import Final

from src.schemas.requirements import HAND_LAUNCH_DEFAULTS, LAYOUT_LABELS, VTAIL_PUSHER_LAYOUT, OperationalRequirements
from src.tools.sizing.topology import (ELECTRIC_MAX_ENDURANCE_H, ELECTRIC_MAX_MTOW_KG, GROUP1_UPPER_KG, GROUP2_UPPER_KG,
                                       GROUP3_UPPER_KG)
from src.units import LB_TO_KG

_DEFAULTS: Final = {name: field.default for name, field in OperationalRequirements.model_fields.items()}
LB_ROUND_STEP: Final[int] = 5  # the group limits are quoted to the nearest 5 lb (20, 55, 1,320)


def _lb(kg: float) -> str:
    """'20 lb' for a mass in kg, rounded to the nearest LB_ROUND_STEP."""
    return f"{LB_ROUND_STEP * round(kg / LB_TO_KG / LB_ROUND_STEP):,} lb"


SELECT_FIELDS: Final[tuple[str, ...]] = (
    "payload_model", "payload_sensor_type", "airframe_topology", "airframe_layout", "launch_method", "propulsion_type",
    "group_constraint", "wing_material", "flight_controller", "battery_chemistry")

_HAND_MTOW_KG: Final[float] = HAND_LAUNCH_DEFAULTS["hand_launch_max_mtow_kg"]
_HAND_STALL_MS: Final[float] = HAND_LAUNCH_DEFAULTS["hand_launch_max_stall_speed_ms"]

# Under the configuration selects while a V-tail pusher is set to take off from a runway, which the schema refuses.
VTAIL_RUNWAY_CAPTION: Final[str] = (f"A {LAYOUT_LABELS[VTAIL_PUSHER_LAYOUT]} never takes off from a runway: choose a "
                                    "hand launch, a quadplane, or the Pod-and-boom tractor.")
# ... and while a stated Group 1 is set to take off from a runway (requirements.GROUP1_NO_RUNWAY).
GROUP1_RUNWAY_CAPTION: Final[str] = ("Group 1 never takes off from a runway: it is hand-launched and lands on its belly, "
                                     "with no landing gear. Choose hand launch as the Launch, or Group 2 or 3 as the "
                                     "Size class for a runway take-off.")

FIELD_HELP: Final[dict[str, str]] = {
    "payload_model": "A catalogue camera or sensor fills in its datasheet mass and power. Custom keeps the numbers "
                     "you type.",
    "payload_sensor_type": "Only for a Custom payload. Says where it sits: an EO or EO/IR camera hangs outside on a "
                           "chin turret, an imager looks through a belly window, radar and radio payloads "
                           "sit inside. Not stated: inside the pod, looking down (the default).",
    "payload_mass_kg": "Mass of the payload in kg. Examples: 1 kg (small fixed-wing), 3 kg, 20 kg (hybrid quadplane).",
    "payload_power_w": "Electrical power the payload draws in W. Examples: 15 W, 30 W, 300 W.",
    "endurance_hours": f"Hours on station. Examples: up to {ELECTRIC_MAX_ENDURANCE_H:g} h electric, 12 h hybrid.",
    "combat_radius_km": "Distance from base to the farthest point, in km. The mission flies out and back, so both "
                        "legs count. Examples: 10–15 km, 150 km.",
    "cruise_speed_ms": "Speed in cruise, in m/s. Examples: 18 m/s, 22 m/s, 40 m/s.",
    "design_wind_ms": f"Headwind the aircraft must still make progress against, in m/s. "
                      f"{_DEFAULTS['design_wind_ms']:g} means no wind (the default); it must stay below the cruise "
                      "speed.",
    "ground_antenna_height_m": "Height of the ground-station antenna above the ground, in m. Default "
                               f"{_DEFAULTS['ground_antenna_height_m']:g} m; it sets the radio line of sight.",
    "service_ceiling_m": "Highest altitude the aircraft must reach, above sea level, in m. Examples: 500 m, 4000 m.",
    "max_stall_speed_ms": "Slowest speed the wing may stall at when taking off, in m/s. Lower means a bigger wing. "
                          "Examples: 13 m/s, 16 m/s, 25 m/s.",
    "takeoff_altitude_m": "Height of the take-off site above sea level, in m. "
                          f"{_DEFAULTS['takeoff_altitude_m']:g} = at sea level (the default); it must be below the "
                          "service ceiling.",
    "isa_temperature_offset_c": f"{_DEFAULTS['isa_temperature_offset_c']:g} = standard day (15 °C at sea level); "
                                "+20 = a hot day.",
    "hand_launch_max_mtow_kg": f"Heaviest aircraft you can throw by hand. The limit is {_HAND_MTOW_KG:g} kg "
                               f"({_lb(_HAND_MTOW_KG)}), which is also the default.",
    "hand_launch_max_stall_speed_ms": "Only takes effect when it is below the mission's max stall speed: the design "
                                      f"is sized to the lower of the two. Default {_HAND_STALL_MS:.2f} m/s.",
    "airframe_topology": "auto: fixed-wing with a runway or a hand launch, VTOL quadplane without.",
    "airframe_layout": "Pod-and-boom tractor: nose propeller, conventional tail. Single-boom V-tail pusher: "
                       "propeller at the boom end behind a V-tail, launched by hand or vertically (quadplane), "
                       "never from a runway: wheels tall enough to keep its propeller off the ground tip it over. "
                       "The pod is flat-sided (width × height × length) on a Group 1 aircraft with its payload "
                       "outside that takes off from a runway, or that is a hand-launched V-tail pusher with an EPP "
                       "wing; otherwise it is round (any other hand-launched aircraft, which lands on its belly on a "
                       "round pod, a quadplane with lift booms, an internal payload, or Group 2 and up).",
    "launch_method": "auto: off a runway if there is one, else VTOL. hand: a hand-launched fixed-wing "
                     "(Group 1, no runway). Group 1 never takes off from a runway. A V-tail pusher never takes off "
                     "from a runway: on auto it is thrown.",
    "propulsion_type": "auto: battery-electric, falling back to series-hybrid when electric cannot close or its "
                       f"design is outside the electric envelope (over {ELECTRIC_MAX_MTOW_KG:g} kg or over "
                       f"{ELECTRIC_MAX_ENDURANCE_H:g} h).",
    "battery_chemistry": ("auto: Li-ion cells or LiPo packs, whichever makes the lighter design. High-voltage LiPo "
                          "and semi-solid-state packs are used only when chosen here; no independent test of them "
                          "was found, and the report says so."),
    "group_constraint": f"US DoD size class: Group 1 is up to {GROUP1_UPPER_KG:g} kg ({_lb(GROUP1_UPPER_KG)}), "
                        f"Group 2 up to {GROUP2_UPPER_KG:g} kg ({_lb(GROUP2_UPPER_KG)}), Group 3 up to "
                        f"{GROUP3_UPPER_KG:g} kg ({_lb(GROUP3_UPPER_KG)}). auto: set by the design's mass. Group 1 is "
                        "hand-launched and lands on its belly (no landing gear), never from a runway.",
    "wing_material": "EPP foam: a foam wing and tail on a carbon spar. Only for a hand-launched fixed-wing "
                     "on a layout with kit parts (pod-and-boom tractor, single-boom V-tail pusher).",
    "flight_controller": "Cube Orange+: flight controller only, Jetson optional. ARK Jetson PAB: flight controller "
                         "and Jetson Orin NX 16 GB on one board stack.",
}
