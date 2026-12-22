"""The laser kit settings form without Streamlit: display units, validation, the diff in words, and the schema form."""
import json
from typing import Any

import pytest
from pydantic import ValidationError

from src.api.schema_payload import build_schema
from src.schemas.fabrication import DEFAULT_FABRICATION, FabricationSettings, changed_fields
from src.ui import fabrication_panel, kit_form as kit
from src.ui.kit_form import (ADVANCED_CAPTION, KIT_CAPTION, SCALAR_FIELDS, KitForm, build_settings, kit_diff,
                             kit_form, settings_from_form)


def _edit(settings: FabricationSettings, **values: Any) -> KitForm:
    form = kit_form(settings)
    return form.model_copy(update={"values": {**form.values, **values}})


def test_untouched_settings_are_the_parents_exactly() -> None:  # Review Focus 2
    parent = DEFAULT_FABRICATION.model_copy(update={"kerf_m": 0.0001234567890123456,
                                                    "rods_m": (0.0031234567, 0.004)})
    assert settings_from_form(kit_form(parent), parent) == (parent, [])
    through_json = KitForm.model_validate(json.loads(kit_form(parent).model_dump_json(by_alias=True)))
    assert settings_from_form(through_json, parent) == (parent, [])
    edited, errors = settings_from_form(_edit(parent, bed_width_m=500.0), parent)
    assert errors == [] and edited is not None and changed_fields(parent, edited) == ("bed_width_m",)


def test_a_fraction_of_a_layer_is_refused_not_cut() -> None:
    assert FabricationSettings.model_fields["overwrap_max_layers"].annotation is int
    settings, errors = settings_from_form(_edit(DEFAULT_FABRICATION, overwrap_max_layers=12.5), DEFAULT_FABRICATION)
    label = kit.field_label("overwrap_max_layers")
    assert settings is None and errors == [f"Laser kit: {label}: enter a whole number"]
    whole, none = settings_from_form(_edit(DEFAULT_FABRICATION, overwrap_max_layers=12.0), DEFAULT_FABRICATION)
    assert none == [] and whole is not None and whole.overwrap_max_layers == 12


def test_blank_and_invalid_values_are_worded_like_the_panel() -> None:
    settings, errors = settings_from_form(_edit(DEFAULT_FABRICATION, bed_width_m=None), DEFAULT_FABRICATION)
    assert settings is None and errors == ["Laser kit: Bed width (mm): enter a number"]
    form = kit_form(DEFAULT_FABRICATION)
    no_rib = form.model_copy(update={"sheets": [
        row.model_copy(update={"families": row.families.replace("rib", "").strip(", ")}) for row in form.sheets]})
    _, errors = settings_from_form(no_rib, DEFAULT_FABRICATION)
    assert errors == ["Laser kit: part family 'rib' must be on exactly one sheet, found 0"]


def test_the_form_refuses_unknown_keys_and_oversize_input() -> None:
    form = json.loads(kit_form(DEFAULT_FABRICATION).model_dump_json(by_alias=True))
    for bad in ({**form, "extra": 1}, {**form, "values": {**form["values"], "bed_width": 1.0}},
                {**form, "rods": "1" * 501}, {**form, "sheets": form["sheets"] * 51},
                {**form, "values": {**form["values"], "kerf_m": float("inf")}},
                {**form, "sheets": [{**form["sheets"][0], "Name": "n" * 201}]}):
        with pytest.raises(ValidationError):
            KitForm.model_validate(bad)


def test_diff_rows_use_the_panels_words_and_units() -> None:
    new = DEFAULT_FABRICATION.model_copy(update={"bed_width_m": 0.5, "rods_m": (0.003, 0.004, 0.005, 0.006)})
    assert kit_diff(DEFAULT_FABRICATION, new) == [("Bed width (mm)", "600", "500"),
                                                  ("Rods", "5 entries", "4 entries: removed 8 mm")]
    assert kit_diff(DEFAULT_FABRICATION, DEFAULT_FABRICATION) == []
    noisy = DEFAULT_FABRICATION.model_copy(update={"kerf_m": DEFAULT_FABRICATION.kerf_m * (1 + 1e-15)})
    assert kit_diff(DEFAULT_FABRICATION, noisy) == []


def test_diff_rows_name_added_and_removed_stock() -> None:
    first = DEFAULT_FABRICATION.sheets[0]
    thicker = first.model_copy(update={"density_kg_m3": 700.0})
    other = DEFAULT_FABRICATION.model_copy(update={"sheets": (thicker, *DEFAULT_FABRICATION.sheets[1:]),
                                                   "tubes": (*DEFAULT_FABRICATION.tubes,
                                                             DEFAULT_FABRICATION.tubes[0].model_copy(
                                                                 update={"od_m": 0.03, "id_m": 0.028}))})
    ((sheets, old_sheets, new_sheets), (tubes, old_tubes, new_tubes)) = kit_diff(DEFAULT_FABRICATION, other)
    assert sheets == "Sheets" and old_sheets == f"{len(DEFAULT_FABRICATION.sheets)} entries"
    assert "700 kg/m3" in new_sheets and "680 kg/m3" in new_sheets and "added" in new_sheets and "removed" in new_sheets
    assert (tubes, new_tubes.endswith("added 30 × 28 mm")) == ("Tubes", True)
    assert old_tubes == f"{len(DEFAULT_FABRICATION.tubes)} entries"


def test_every_setting_is_in_the_schema_form() -> None:
    form = build_schema()["fabrication"]["form"]
    keys = [field["key"] for field in (*form["core"], *form["advanced"])]
    assert sorted(keys) == sorted(SCALAR_FIELDS) and len(keys) == len(set(keys))
    assert [t["key"] for t in form["tables"]] == ["sheets", "tubes"]
    assert [x["key"] for x in form["lists"]] == ["rods", "dbox"]
    assert form["caption"] == KIT_CAPTION + "." and form["advanced_caption"] == ADVANCED_CAPTION
    assert form["advanced_title"] == "Structural allowables (advanced)"
    assert form["defaults"] == json.loads(kit_form(DEFAULT_FABRICATION).model_dump_json(by_alias=True))
    columns = {t["key"]: [c["name"] for c in t["columns"]] for t in form["tables"]}
    assert columns["sheets"] == list(form["defaults"]["sheets"][0]) and columns["tubes"] == list(
        form["defaults"]["tubes"][0])


def test_a_field_states_its_label_help_bounds_and_whole() -> None:
    form = build_schema()["fabrication"]["form"]
    fields = {f["key"]: f for f in (*form["core"], *form["advanced"])}
    bed = fields["bed_width_m"]
    assert bed["label"] == "Bed width (mm)" and bed["help"] == FabricationSettings.model_fields[
        "bed_width_m"].description
    assert (bed["min"], bed["max"], bed["min_exclusive"], bed["whole"]) == (kit.bounds("bed_width_m")[0],
                                                                            kit.bounds("bed_width_m")[1], True, False)
    assert fields["overwrap_max_layers"]["whole"] is True
    assert [f["key"] for f in form["core"]] == list(kit.CORE_LABELS)


def test_the_streamlit_panel_reuses_the_moved_names() -> None:
    for name in ("SCALAR_FIELDS", "CORE_LABELS", "display_values", "sheet_rows", "tube_rows",
                 "rods_text", "dbox_text", "build_settings", "field_label", "SHEET_HELP", "TUBE_HELP", "RODS_HELP",
                 "DBOX_HELP"):
        assert getattr(fabrication_panel, name) is getattr(kit, name)
    assert fabrication_panel._as_shown is kit.as_shown
    assert (fabrication_panel._bounds, fabrication_panel._step) == (kit.bounds, kit.step)
    assert build_settings is kit.build_settings
