"""Pure builders for GET /api/schema and GET /api/references: the form's own lists, labels, bounds and examples."""
import re
from pathlib import Path
from typing import Any, Final, Optional, Sequence

from src.schemas.assumptions import DEFAULT_ASSUMPTIONS, DesignAssumptions
from src.schemas.fabrication import DEFAULT_FABRICATION, FabricationSettings
from src.schemas.payload_catalog import payload_choices, payload_label, payload_spec
from src.schemas.requirements import LAYOUT_LABELS, MISSION_NAME_MAX_CHARS, WING_MATERIAL_LABELS
from src.ui import form_choices, kit_form, presenters
from src.ui.chat_text import MAX_MESSAGE_CHARS
from src.ui.assumption_fields import ASSUMPTION_GROUP_HELP, ASSUMPTION_GROUPS, EPP_ASSUMPTION_GROUP
from src.ui.examples import EXAMPLE_MISSIONS
from src.ui.plain_labels import FIELD_LABELS, FLIGHT_CONTROLLER_NAMES, choice_label

PARSE_MAX_CHARS: Final[int] = 2000
IMAGES_DIR: Final[Path] = Path(__file__).resolve().parents[2] / "docs" / "images" / "references"
# Example name -> white-background render in IMAGES_DIR (served by id, never by a name from the URL).
REFERENCE_IMAGES: Final[dict[str, str]] = {
    "G1 electric fixed-wing (reference)": "g1_tractor.png",
    "G2 electric quadplane (reference)": "g2_quad.png",
    "G3 hybrid quadplane (reference, experimental)": "g3_hybrid.png",
    "G2 V-tail pusher quadplane (reference)": "g2_vtail_quad.png",
    "G1 hand-launched fixed-wing (reference)": "g1_hand.png",
    "G1 hand-launched EPP fixed-wing (reference)": "g1_epp.png",
}
FALLBACK_SECTION: Final[str] = "More"


def _number_keys(section: str) -> tuple[str, ...]:
    return tuple(field[0] for field in presenters.NUMBER_FIELDS[section])


# Where each sheet field sits: (section title, keys in order). Number keys come from NUMBER_FIELDS, never retyped.
SHEET_PLACEMENT: Final[tuple[tuple[str, tuple[str, ...]], ...]] = (
    ("Name", ("mission_name",)),
    ("Payload", ("payload_model", "payload_sensor_type", *_number_keys("Payload"))),
    ("Mission", _number_keys("Mission")),
    ("Envelope", _number_keys("Envelope")),
    ("Configuration", ("airframe_topology", "airframe_layout", "launch_method", "propulsion_type", "battery_chemistry",
                       "group_constraint", "runway_available", "wing_material", *_number_keys("Hand launch"))),
    ("Avionics", ("flight_controller", "companion_computer", "airspeed_sensor_fitted")),
)
_NON_SLUG: Final[re.Pattern[str]] = re.compile(r"[^a-z0-9]+")


def reference_id(name: str) -> str:
    return _NON_SLUG.sub("-", name.lower()).strip("-")


def _options(field: str, values: tuple[Any, ...]) -> list[dict[str, Any]]:
    return [{"value": value, "label": choice_label(field, value)} for value in values]


def _payloads() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for name in payload_choices():
        spec = payload_spec(name)  # None for Custom: no datasheet values
        rows.append({"value": name, "label": payload_label(name),
                     "mass_kg": None if spec is None else spec.mass_kg,
                     "power_w": None if spec is None else spec.power_w})
    return rows


def _choices(payloads: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    return {
        "airframe_topology": _options("airframe_topology", form_choices.AIRFRAMES),
        "airframe_layout": [{"value": v, "label": LAYOUT_LABELS[v]} for v in form_choices.LAYOUTS],
        "launch_method": _options("launch_method", form_choices.LAUNCHES),
        "propulsion_type": _options("propulsion_type", form_choices.PROPULSION),
        "battery_chemistry": _options("battery_chemistry", form_choices.BATTERY_CHEMISTRIES),
        "group_constraint": _options("group_constraint", form_choices.GROUPS),
        "wing_material": [{"value": v, "label": label} for v, label in WING_MATERIAL_LABELS.items()],
        "flight_controller": [{"value": v, "label": label} for v, label in FLIGHT_CONTROLLER_NAMES.items()],
        "payload_sensor_type": _options("payload_sensor_type", form_choices.SENSOR_TYPES),
        "payload_model": [{"value": row["value"], "label": row["label"]} for row in payloads],
    }


def _sections() -> list[dict[str, Any]]:
    return [{"title": title,
             "fields": [{"key": key, "label": FIELD_LABELS[key], "min": low, "max": high, "step": step, "format": fmt}
                        for key, low, high, step, fmt in fields]}
            for title, fields in presenters.NUMBER_FIELDS.items()]


def _assumption_groups() -> list[dict[str, Any]]:
    defaults: dict[str, Any] = DEFAULT_ASSUMPTIONS.model_dump()
    groups = (*ASSUMPTION_GROUPS.items(), EPP_ASSUMPTION_GROUP)
    return [{"title": title, "help": ASSUMPTION_GROUP_HELP.get(title, ""),
             "fields": [{"key": key, "label": label, "default": defaults[key]} for key, label in fields]}
            for title, fields in groups]


def _kit_fields(names: Sequence[str]) -> list[dict[str, Any]]:
    """The kit's number inputs: label, help and bounds (display units) for each setting."""
    return [{"key": name, "label": kit_form.field_label(name), "help": kit_form.field_help(name),
             "min": kit_form.bounds(name)[0], "max": kit_form.bounds(name)[1],
             "min_exclusive": kit_form.has_strict_minimum(name), "whole": kit_form.is_whole(name)}
            for name in names]


def _kit_columns(columns: Sequence[tuple[str, str]]) -> list[dict[str, str]]:
    return [{"name": name, "kind": kind} for name, kind in columns]


def _kit_form() -> dict[str, Any]:
    """The laser kit's form, in the panel's words; `defaults` is the default settings as a `KitForm`."""
    return {
        "caption": f"{kit_form.KIT_CAPTION}.",
        "advanced_title": kit_form.ADVANCED_TITLE,
        "advanced_caption": kit_form.ADVANCED_CAPTION,
        "core": _kit_fields(tuple(kit_form.CORE_LABELS)),
        "advanced": _kit_fields([n for n in kit_form.SCALAR_FIELDS if n not in kit_form.CORE_LABELS]),
        "tables": [{"key": "sheets", "title": kit_form.SHEETS_TITLE, "help": kit_form.SHEET_HELP,
                    "columns": _kit_columns(kit_form.SHEET_COLUMNS)},
                   {"key": "tubes", "title": kit_form.TUBES_TITLE, "help": kit_form.TUBE_HELP,
                    "columns": _kit_columns(kit_form.TUBE_COLUMNS)}],
        "lists": [{"key": "rods", "label": kit_form.RODS_LABEL, "help": kit_form.RODS_HELP},
                  {"key": "dbox", "label": kit_form.DBOX_LABEL, "help": kit_form.DBOX_HELP}],
        "limits": {"cell_chars": kit_form.MAX_CELL_CHARS, "list_chars": kit_form.MAX_LIST_CHARS,
                   "table_rows": kit_form.MAX_TABLE_ROWS},
        "defaults": kit_form.kit_form(DEFAULT_FABRICATION).model_dump(mode="json", by_alias=True),
    }


def sheet_layout(field_keys: Sequence[str]) -> list[dict[str, Any]]:
    """Sections of the sheet over the given keys; keys no section places go last under FALLBACK_SECTION."""
    present: set[str] = set(field_keys)
    sections: list[dict[str, Any]] = []
    for title, keys in SHEET_PLACEMENT:
        kept: list[str] = [key for key in keys if key in present]
        if kept:
            sections.append({"title": title, "keys": kept})
    placed: set[str] = {key for _, keys in SHEET_PLACEMENT for key in keys}
    unplaced: list[str] = [key for key in field_keys if key not in placed]
    if unplaced:
        sections.append({"title": FALLBACK_SECTION, "keys": unplaced})
    return sections


def build_schema() -> dict[str, Any]:
    first = next(iter(EXAMPLE_MISSIONS.values()))
    payloads: list[dict[str, Any]] = _payloads()
    defaults: dict[str, Any] = presenters.form_defaults(first)
    return {
        "sections": _sections(),
        "choices": _choices(payloads),
        "payloads": payloads,
        "labels": dict(FIELD_LABELS),
        "defaults": defaults,
        "layout": sheet_layout(list(defaults)),
        "assumptions": {"groups": _assumption_groups(), "json_schema": DesignAssumptions.model_json_schema()},
        "fabrication": {"defaults": DEFAULT_FABRICATION.model_dump(mode="json"),
                        "json_schema": FabricationSettings.model_json_schema(), "form": _kit_form()},
        "limits": {"description_max_chars": PARSE_MAX_CHARS, "mission_name_max_chars": MISSION_NAME_MAX_CHARS,
                   "chat_max_chars": MAX_MESSAGE_CHARS},
    }


def reference_image_path(ref_id: str) -> Optional[Path]:
    """The render for a reference id, or None when the id is unknown or the file is missing."""
    for name, filename in REFERENCE_IMAGES.items():
        path: Path = IMAGES_DIR / filename
        if reference_id(name) == ref_id and path.is_file():
            return path
    return None


def build_references() -> list[dict[str, Any]]:
    refs: list[dict[str, Any]] = []
    for name, req in EXAMPLE_MISSIONS.items():
        ref_id: str = reference_id(name)
        has_image: bool = reference_image_path(ref_id) is not None
        refs.append({"id": ref_id, "name": name, "requirements": presenters.form_defaults(req),
                     "image_url": f"/api/references/{ref_id}/image" if has_image else None})
    return refs
