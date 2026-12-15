"""Pure builders for GET /api/schema and GET /api/references: the form's own lists, labels, bounds and examples."""
import re
from pathlib import Path
from typing import Any, Final, Optional

from src.schemas.assumptions import DEFAULT_ASSUMPTIONS, DesignAssumptions
from src.schemas.fabrication import DEFAULT_FABRICATION, FabricationSettings
from src.schemas.payload_catalog import payload_choices, payload_label, payload_spec
from src.schemas.requirements import LAYOUT_LABELS, WING_MATERIAL_LABELS
from src.ui import form_choices, presenters
from src.ui.assumption_fields import ASSUMPTION_GROUP_HELP, ASSUMPTION_GROUPS
from src.ui.examples import EXAMPLE_MISSIONS
from src.ui.plain_labels import FIELD_LABELS, FLIGHT_CONTROLLER_NAMES, choice_label

PARSE_MAX_CHARS: Final[int] = 2000
IMAGES_DIR: Final[Path] = Path(__file__).resolve().parents[2] / "docs" / "images" / "references"
# Example name -> white-background render in IMAGES_DIR (served by id, never by a name from the URL).
REFERENCE_IMAGES: Final[dict[str, str]] = {
    "G1 electric fixed-wing (reference)": "g1_tractor.png",
    "G2 electric quadplane (reference)": "g2_quad.png",
    "G3 hybrid quadplane (reference, experimental)": "g3_hybrid.png",
    "G1 V-tail pusher fixed-wing (reference)": "g1_vtail.png",
    "G2 V-tail pusher quadplane (reference)": "g2_vtail_quad.png",
    "G1 hand-launched fixed-wing (reference)": "g1_hand.png",
    "G1 hand-launched EPP fixed-wing (reference)": "g1_epp.png",
}
# The two EPP densities are model fields the Streamlit panel does not list; the API still sends all 16 assumptions.
EPP_GROUP: Final[tuple[str, tuple[tuple[str, str], ...]]] = (
    "EPP foam wing", (("epp_panel_density_kg_m3", "EPP panel density (kg/m³)"),
                      ("epp_block_density_kg_m3", "EPP block density (kg/m³)")))
EPP_GROUP_HELP: Final[str] = "Used for the hand-launched EPP foam wing (research estimates, flagged)."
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


def _choices() -> dict[str, list[dict[str, Any]]]:
    return {
        "airframe_topology": _options("airframe_topology", form_choices.AIRFRAMES),
        "airframe_layout": [{"value": v, "label": LAYOUT_LABELS[v]} for v in form_choices.LAYOUTS],
        "launch_method": _options("launch_method", form_choices.LAUNCHES),
        "propulsion_type": _options("propulsion_type", form_choices.PROPULSION),
        "group_constraint": _options("group_constraint", form_choices.GROUPS),
        "wing_material": [{"value": v, "label": label} for v, label in WING_MATERIAL_LABELS.items()],
        "flight_controller": [{"value": v, "label": label} for v, label in FLIGHT_CONTROLLER_NAMES.items()],
        "payload_model": [{"value": row["value"], "label": row["label"]} for row in _payloads()],
    }


def _sections() -> list[dict[str, Any]]:
    return [{"title": title,
             "fields": [{"key": key, "label": FIELD_LABELS[key], "min": low, "max": high, "step": step, "format": fmt}
                        for key, low, high, step, fmt in fields]}
            for title, fields in presenters.NUMBER_FIELDS.items()]


def _assumption_groups() -> list[dict[str, Any]]:
    defaults: dict[str, Any] = DEFAULT_ASSUMPTIONS.model_dump()
    groups: dict[str, tuple[tuple[str, str], ...]] = {**ASSUMPTION_GROUPS, EPP_GROUP[0]: EPP_GROUP[1]}
    helps: dict[str, str] = {**ASSUMPTION_GROUP_HELP, EPP_GROUP[0]: EPP_GROUP_HELP}
    return [{"title": title, "help": helps.get(title, ""),
             "fields": [{"key": key, "label": label, "default": defaults[key]} for key, label in fields]}
            for title, fields in groups.items()]


def build_schema() -> dict[str, Any]:
    first = next(iter(EXAMPLE_MISSIONS.values()))
    return {
        "sections": _sections(),
        "choices": _choices(),
        "payloads": _payloads(),
        "labels": dict(FIELD_LABELS),
        "defaults": presenters.form_defaults(first),
        "assumptions": {"groups": _assumption_groups(), "json_schema": DesignAssumptions.model_json_schema()},
        "fabrication": {"defaults": DEFAULT_FABRICATION.model_dump(mode="json"),
                        "json_schema": FabricationSettings.model_json_schema()},
        "limits": {"description_max_chars": PARSE_MAX_CHARS},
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
