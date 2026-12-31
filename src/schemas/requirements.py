"""Operational requirements: the validated contract between the LLM parser and the physics tools."""

from dataclasses import dataclass
from typing import Any, Callable, Final, Iterator, Literal, Mapping, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from src.schemas.assumptions import Chemistry
from src.schemas.retired_payloads import retire_requirement_payload
from src.units import HOUR_TO_S, KM_TO_M

# No "lidar": removed 2026-12-17 (user decision); saved records naming it load through retired_payloads.
SensorType = Literal["eo", "eo_ir", "sar", "multispectral", "hyperspectral", "sigint", "comms_relay"]
FlightControllerId = Literal["cube_orange_plus", "ark_jetson_pab"]
CUBE_ORANGE_PLUS: Final[str] = "cube_orange_plus"
ARK_JETSON_PAB: Final[str] = "ark_jetson_pab"  # carries the Jetson Orin NX on the same board stack
# Defined here, not in payload_catalog, because components -> requirements; payload_catalog re-exports it.
CUSTOM_PAYLOAD: Final[str] = "custom"
LaunchChoice = Literal["auto", "runway", "hand"]
AirframeLayout = Literal["pod_boom_tractor", "single_boom_vtail_pusher", "twin_boom_htail_pusher",
                         "twin_boom_inverted_v_pusher", "flying_wing"]
LAYOUT_LABELS: Final[dict[str, str]] = {
    "pod_boom_tractor": "Pod-and-boom tractor",
    "single_boom_vtail_pusher": "Single-boom V-tail pusher",
    "twin_boom_htail_pusher": "Twin-boom H-tail pusher",
    "twin_boom_inverted_v_pusher": "Twin-boom inverted-V pusher",
    "flying_wing": "Flying wing",
}
# (layout, topology) pairs that are built; grows as layouts land.
ENABLED_LAYOUTS: Final[frozenset[tuple[str, str]]] = frozenset({
    ("pod_boom_tractor", "fixed_wing"), ("pod_boom_tractor", "quadplane_vtol"),
    ("single_boom_vtail_pusher", "fixed_wing"), ("single_boom_vtail_pusher", "quadplane_vtol"),
})
VTAIL_PUSHER_LAYOUT: Final[str] = "single_boom_vtail_pusher"
# The V-tail pusher has no wheels (user decision 2026-12-26, "No wheels"): its propeller, at the end of the tail
# boom, must clear the ground at take-off, and gear that tall tips the aircraft over (the retired g1_vtail reference
# on wheels: 68.5 degrees against a 61.6 degree limit; Task 13g brief). It is launched by hand or vertically, never
# from a runway: a stated runway launch is refused, and `auto` resolves to a hand launch on a fixed-wing
# (`topology.resolved_launch_method`, the ruling of Task 13g fix round 1).
VTAIL_PUSHER_NO_RUNWAY: Final[str] = "a single-boom V-tail pusher cannot take off from a runway"
# Group 1 has no wheels (user decision 2026-12-30: "Group 1 should be built only in the no landing gear
# configuration"; Task 18): a STATED Group 1 (group_constraint=1) is hand-launched and belly-landed, or vertical, never
# off a runway; wheels stay for Groups 2 and 3. The class left on auto is known only after sizing, and a runway design
# that sizes into Group 1 is not refused (the tests' wheeled g1 is one; an after-merge item).
GROUP1_NO_RUNWAY: Final[str] = "a Group 1 aircraft cannot take off from a runway"
# Layouts whose laser-cut kit parts exist, so the only ones an EPP wing can be built for (build_kit.py's
# BUILT_LAYOUT_PARTS holds the same two; requirements cannot import it).
EPP_LAYOUTS: Final[tuple[str, ...]] = ("pod_boom_tractor", "single_boom_vtail_pusher")
WingMaterial = Literal["built_up", "epp"]
BUILT_UP_WING: Final[WingMaterial] = "built_up"  # the balsa-and-film wing, the default
EPP_WING: Final[WingMaterial] = "epp"  # the foam wing choice (compare `wing_material` with this, not a literal)
WING_MATERIAL_LABELS: Final[dict[str, str]] = {BUILT_UP_WING: "Built-up (balsa and film)", EPP_WING: "EPP foam"}
EPP_NEEDS_HAND_LAUNCH: Final[str] = "EPP wings are for hand-launched Group 1 fixed-wings"
# Hand-launch limits (None on the requirement = these defaults). The mass ceiling is the Group 1 limit (20 lb), so
# a hand-launched design can never leave Group 1; the stall cap is the throw speed (10 m/s) over the 1.2 margin.
HAND_LAUNCH_MTOW_CEILING_KG: Final[float] = 9.07
HAND_LAUNCH_THROW_SPEED_MS: Final[float] = 10.0
HAND_LAUNCH_STALL_MARGIN: Final[float] = 1.2  # take-off safety convention: throw speed >= 1.2 x stall speed
DEFAULT_HAND_LAUNCH_STALL_CAP_MS: Final[float] = HAND_LAUNCH_THROW_SPEED_MS / HAND_LAUNCH_STALL_MARGIN
MAX_HAND_LAUNCH_STALL_CAP_MS: Final[float] = 20.0
HAND_LAUNCH_DEFAULTS: Final[dict[str, float]] = {  # what a None hand-launch limit means, by field
    "hand_launch_max_mtow_kg": HAND_LAUNCH_MTOW_CEILING_KG,
    "hand_launch_max_stall_speed_ms": DEFAULT_HAND_LAUNCH_STALL_CAP_MS}
MAX_TAKEOFF_ALTITUDE_M: Final[float] = 5000.0  # take-off site bounds (AMSL and ISA offset), shared with FPV
ISA_OFFSET_MIN_C: Final[float] = -40.0
ISA_OFFSET_MAX_C: Final[float] = 40.0
GROUND_ANTENNA_MIN_M: Final[float] = 0.5  # datalink ground antenna height bounds (schema and form share them)
GROUND_ANTENNA_MAX_M: Final[float] = 30.0
PAYLOAD_EDIT_TOLERANCE: Final[float] = 1e-6  # kg and W: typed back to the datasheet value counts as unedited


MISSION_NAME_MAX_CHARS: Final[int] = 200


# ------------------------------------------------------------------------------------- the rules between fields ---
def _headwind(v: Mapping[str, Any]) -> Optional[str]:
    if v["design_wind_ms"] < v["cruise_speed_ms"]:
        return None
    return (f"design wind {v['design_wind_ms']} m/s must be below the cruise speed {v['cruise_speed_ms']} m/s: the "
            "aircraft could not make headway on ingress")


def _takeoff_altitude(v: Mapping[str, Any]) -> Optional[str]:
    if v["takeoff_altitude_m"] < v["service_ceiling_m"]:
        return None
    return (f"take-off altitude {v['takeoff_altitude_m']} m must be below the service ceiling "
            f"{v['service_ceiling_m']} m (both above mean sea level)")


def _launch(v: Mapping[str, Any]) -> Optional[str]:
    """The launch method, the topology and the runway must agree (see `resolved_launch_method`)."""
    topology, method, has_runway = v["airframe_topology"], v["launch_method"], v["runway_available"]
    if topology == "quadplane_vtol":
        return None if method == "auto" else "a quadplane launches vertically: set launch_method='auto'"
    stays_quadplane: bool = topology == "auto" and method == "auto" and not has_runway
    if has_runway or stays_quadplane or method == "hand":
        return None
    if method == "runway":
        return ("launch_method='runway' needs runway_available=True; without a runway a fixed-wing "
                "launches by hand")
    return "a fixed-wing without a runway needs launch_method='hand' (or choose a VTOL quadplane)"


def _layout_is_built(v: Mapping[str, Any]) -> Optional[str]:
    """A layout must be built for the topology; `auto` can resolve to either, so both must be."""
    if v["airframe_topology"] != "auto":
        topologies: tuple[str, ...] = (v["airframe_topology"],)
    else:  # a hand launch rules the quadplane out
        topologies = ("fixed_wing",) if v["launch_method"] == "hand" else ("fixed_wing", "quadplane_vtol")
    missing = [t for t in topologies if (v["airframe_layout"], t) not in ENABLED_LAYOUTS]
    if not missing:
        return None
    available = sorted({f"{layout} ({topology})" for layout, topology in ENABLED_LAYOUTS})
    return (f"airframe layout {v['airframe_layout']!r} is not available yet for {', '.join(missing)}; available: "
            f"{', '.join(available)}")


def takes_off_from_a_runway(v: Mapping[str, Any]) -> bool:
    """Whether the requirements state a runway launch for a fixed-wing (a quadplane's is `_launch`'s to refuse). It
    counts without a runway too: `_launch` refuses the missing runway on its own."""
    return v["launch_method"] == "runway" and v["airframe_topology"] != "quadplane_vtol"


def group1_takes_off_from_a_runway(v: Mapping[str, Any]) -> bool:
    """Whether a stated Group 1 is set to take off from a runway: a stated runway launch, or `auto` beside a runway on
    a fixed-wing (which resolves to one, except on a V-tail pusher, which `auto` throws)."""
    if v["group_constraint"] != 1 or v["airframe_topology"] == "quadplane_vtol":
        return False
    is_auto_off_a_runway: bool = (v["launch_method"] == "auto" and bool(v["runway_available"])
                                  and v["airframe_layout"] != VTAIL_PUSHER_LAYOUT)
    return v["launch_method"] == "runway" or is_auto_off_a_runway


def _group1_launch(v: Mapping[str, Any]) -> Optional[str]:
    """A stated Group 1 is hand-launched or vertical, never off a runway (GROUP1_NO_RUNWAY)."""
    if not group1_takes_off_from_a_runway(v):
        return None
    return (f"{GROUP1_NO_RUNWAY}: Group 1 is hand-launched and lands on its belly, with no landing gear; set "
            "launch_method='hand', or group_constraint=2 or 3 for a runway take-off on wheels")


def _vtail_pusher_launch(v: Mapping[str, Any]) -> Optional[str]:
    """A V-tail pusher is launched by hand or vertically, never from a runway (VTAIL_PUSHER_NO_RUNWAY)."""
    if v["airframe_layout"] != VTAIL_PUSHER_LAYOUT or not takes_off_from_a_runway(v):
        return None
    return (f"{VTAIL_PUSHER_NO_RUNWAY}: its propeller, at the end of the tail boom, would need landing gear so tall "
            "to clear the ground that the aircraft would tip over; set launch_method='hand', choose a VTOL quadplane, "
            "or take the pod_boom_tractor layout for a runway")


def _epp_launch(v: Mapping[str, Any]) -> Optional[str]:
    """An EPP wing needs a hand-launched fixed-wing (quadplanes force launch_method='auto'). Group 1 follows from the
    hand-launch mass limit, which never exceeds the Group 1 ceiling."""
    if v["wing_material"] != EPP_WING or v["launch_method"] == "hand":
        return None
    return f"{EPP_NEEDS_HAND_LAUNCH}: set launch_method='hand' (no runway, no VTOL)"


def _epp_layout(v: Mapping[str, Any]) -> Optional[str]:
    """An EPP wing needs a layout with kit parts."""
    if v["wing_material"] != EPP_WING or v["airframe_layout"] in EPP_LAYOUTS:
        return None
    return (f"an EPP wing is not available yet for airframe layout {v['airframe_layout']!r}; available: "
            f"{', '.join(EPP_LAYOUTS)}")


@dataclass(frozen=True)
class FieldRule:
    """A rule between fields: the ones it reads, and why their values break it (None when they do not)."""
    reads: tuple[str, ...]
    broken: Callable[[Mapping[str, Any]], Optional[str]]


# In the order the schema checks them: it raises the first broken one.
REQUIREMENT_RULES: Final[tuple[FieldRule, ...]] = (
    FieldRule(("design_wind_ms", "cruise_speed_ms"), _headwind),
    FieldRule(("takeoff_altitude_m", "service_ceiling_m"), _takeoff_altitude),
    FieldRule(("airframe_topology", "launch_method", "runway_available"), _launch),
    FieldRule(("airframe_layout", "airframe_topology", "launch_method"), _layout_is_built),
    FieldRule(("airframe_layout", "airframe_topology", "launch_method"), _vtail_pusher_launch),
    FieldRule(("group_constraint", "airframe_layout", "airframe_topology", "launch_method", "runway_available"),
              _group1_launch),
    FieldRule(("wing_material", "launch_method"), _epp_launch),
    FieldRule(("wing_material", "airframe_layout"), _epp_layout),
)


def broken_rules(values: Mapping[str, Any]) -> Iterator[str]:
    """The message of every rule that `values` break, in order. A rule waits for all the fields it reads: leave a
    value out when it is not valid on its own."""
    for rule in REQUIREMENT_RULES:
        message = rule.broken(values) if all(name in values for name in rule.reads) else None
        if message is not None:
            yield message


def with_legacy_launch(data: Any) -> Any:
    """Records saved before launch methods existed could hold a fixed-wing with no runway (the form allowed it); that
    was how a hand launch was expressed. Only an absent launch_method is migrated: a stated one is strict."""
    if (isinstance(data, dict) and "launch_method" not in data and data.get("airframe_topology") == "fixed_wing"
            and data.get("runway_available") is False):
        return {**data, "launch_method": "hand"}
    return data


class OperationalRequirements(BaseModel):
    """User mission requirements. Field units follow the SRS (hours, km) at this I/O boundary;
    use the `*_s` / `*_m` properties inside physics code."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    mission_name: str = Field(..., min_length=1, max_length=MISSION_NAME_MAX_CHARS)
    group_constraint: Optional[Literal[1, 2, 3]] = None  # auto-assigned if None
    propulsion_type: Literal["electric", "series_hybrid", "auto"] = "auto"
    airframe_topology: Literal["fixed_wing", "quadplane_vtol", "auto"] = "auto"
    airframe_layout: AirframeLayout = "pod_boom_tractor"
    payload_mass_kg: float = Field(..., gt=0, le=200.0)
    payload_power_w: float = Field(..., ge=0, le=5000.0)  # continuous hotel load
    endurance_hours: float = Field(..., gt=0.1, le=48.0)
    combat_radius_km: float = Field(..., gt=1.0, le=1000.0)
    cruise_speed_ms: float = Field(..., gt=8.0, le=120.0)
    service_ceiling_m: float = Field(default=3000.0, gt=100.0, le=10000.0)
    max_stall_speed_ms: float = Field(default=16.0, gt=5.0, le=45.0)  # true airspeed at the take-off site
    # Design wind, flown as a headwind on both ingress and egress (ground speed = cruise - wind).
    design_wind_ms: float = Field(default=0.0, ge=0.0, le=40.0)
    # Hot-and-high take-off site: altitude AMSL (the service ceiling is AMSL too) and an ISA temperature offset
    # applied to the whole atmosphere. Hover, VTOL phases and the stall limit use the take-off density.
    takeoff_altitude_m: float = Field(default=0.0, ge=0.0, le=MAX_TAKEOFF_ALTITUDE_M)
    isa_temperature_offset_c: float = Field(default=0.0, ge=ISA_OFFSET_MIN_C, le=ISA_OFFSET_MAX_C)
    # Datalink ground antenna height above the ground: with the aircraft height it sets the radio horizon.
    ground_antenna_height_m: float = Field(default=2.0, ge=GROUND_ANTENNA_MIN_M, le=GROUND_ANTENNA_MAX_M)
    # An airspeed sensor is fitted (user decision: default fitted); False means no sensor part and ARSPD_USE 0.
    airspeed_sensor_fitted: bool = True
    runway_available: bool = False
    # How the aircraft gets airborne. auto: a runway fixed-wing if there is a runway, else a VTOL quadplane.
    # hand: a hand-launched fixed-wing (no runway, no VTOL; Group 1 only). A stated Group 1 never takes a runway.
    launch_method: LaunchChoice = "auto"
    # The wing's construction. epp: a hand-launched fixed-wing with a foam (EPP) wing and tail on a carbon spar.
    wing_material: WingMaterial = BUILT_UP_WING
    # Hand-launch limits, read only when the launch resolves to hand; None keeps the defaults above.
    hand_launch_max_mtow_kg: Optional[float] = Field(default=None, gt=0.0, le=HAND_LAUNCH_MTOW_CEILING_KG)
    hand_launch_max_stall_speed_ms: Optional[float] = Field(default=None, gt=0.0, le=MAX_HAND_LAUNCH_STALL_CAP_MS)
    # Defaults (Cube, no Jetson) keep requirements written before the avionics choice existed unchanged.
    flight_controller: FlightControllerId = CUBE_ORANGE_PLUS
    companion_computer: bool = False  # separate Jetson on its own carrier; only meaningful with the Cube
    # A catalogue payload name, or Custom. payload_mass_kg / payload_power_w stay the values sized with: a model
    # pre-fills them from its datasheet, and the designer may edit either (payload_edited).
    payload_model: str = CUSTOM_PAYLOAD
    # What a Custom payload senses, which decides where it sits (see payload_mount); None: an internal nadir box. A
    # named model's catalogue row wins. Defaults None so requirements saved before the field load unchanged.
    payload_sensor_type: Optional[SensorType] = None
    # The battery chemistry the user asks for (Task 13j); None: the automatic choice, Li-ion or LiPo for an electric
    # pack and LiPo for a hybrid's buffer, which never picks high-voltage LiPo or semi-solid-state.
    battery_chemistry: Optional[Chemistry] = None

    @field_validator("payload_model")
    @classmethod
    def _known_payload(cls, value: str) -> str:
        from src.schemas.payload_catalog import payload_spec  # deferred: payload_catalog -> components -> here

        if value != CUSTOM_PAYLOAD and payload_spec(value) is None:
            raise ValueError(f"unknown payload model {value!r}: choose a catalogue payload or {CUSTOM_PAYLOAD!r}")
        return value

    @property
    def payload_edited(self) -> bool:
        """A catalogue model whose mass or power was changed from its datasheet values."""
        from src.schemas.payload_catalog import payload_edited  # deferred: payload_catalog -> components -> here

        return payload_edited(self.payload_model, self.payload_mass_kg, self.payload_power_w)

    @model_validator(mode="after")
    def _rules_between_fields(self) -> "OperationalRequirements":
        """Raises the first of REQUIREMENT_RULES that is broken."""
        for message in broken_rules(dict(self)):
            raise ValueError(message)
        return self

    @model_validator(mode="before")
    @classmethod
    def _legacy_fixed_wing_without_runway(cls, data: Any) -> Any:
        return with_legacy_launch(data)

    @model_validator(mode="before")
    @classmethod
    def _retired_payload_as_unstated_custom(cls, data: Any) -> Any:
        """A saved record naming the removed LiDAR (model or sensor type) loads as an unstated Custom payload; the
        readers that reopen records say so (retired_payloads.LIDAR_REMOVED_NOTE)."""
        return retire_requirement_payload(data)

    @model_validator(mode="before")
    @classmethod
    def _ark_carries_the_jetson(cls, data: Any) -> Any:
        """The ARK stack already holds the Jetson, so a separate companion is never also counted."""
        if isinstance(data, dict) and data.get("flight_controller") == ARK_JETSON_PAB:
            return {**data, "companion_computer": False}
        return data

    @property
    def pack_chemistry(self) -> str:
        """The chemistry an electric pack is estimated with before a cell is matched."""
        return self.battery_chemistry or "li_ion"

    @property
    def buffer_chemistry(self) -> str:
        """The chemistry a hybrid's buffer pack is matched in."""
        return self.battery_chemistry or "lipo"

    @property
    def jetson_fitted(self) -> bool:
        return self.flight_controller == ARK_JETSON_PAB or self.companion_computer

    def to_context_json(self) -> dict[str, Any]:
        """JSON for LLM context (report facts, design chat): adds `jetson_fitted`, since `companion_computer` alone
        reads as "no Jetson" on an ARK design. Not for re-validation (`extra="forbid"` rejects the added key)."""
        return {**self.model_dump(mode="json"), "jetson_fitted": self.jetson_fitted}

    @property
    def endurance_s(self) -> float:
        return self.endurance_hours * HOUR_TO_S

    @property
    def combat_radius_m(self) -> float:
        return self.combat_radius_km * KM_TO_M
