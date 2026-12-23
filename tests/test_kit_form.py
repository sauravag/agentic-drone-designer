"""The laser kit settings form without Streamlit: display units, validation, the diff in words, and the schema form."""
import json
import re
from typing import Any

import pytest
from pydantic import ValidationError

from src.api.schema_payload import build_schema
from src.schemas.fabrication import ALL_FAMILIES, DEFAULT_FABRICATION, FabricationSettings, TubeStock, changed_fields
from src.ui import fabrication_panel, kit_form as kit
from src.ui.kit_diff import kit_diff
from src.ui.kit_form import (ADVANCED_CAPTION, KIT_CAPTION, SCALAR_FIELDS, KitForm, TubeRow, build_settings,
                             fitting_form, kit_form, settings_from_form)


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


MARGIN_WORDS = ("Laser kit: Margin (mm): 500 leaves no usable bed: twice the margin must be below the bed's smaller "
                "side, Bed height (mm) 400")
TUBE_WORDS = "Laser kit: Tube row {}: inner diameter must be below outer diameter"
CLOTH = {"overwrap_cloth_g_m2": 500.0}


def _tubes(*rows: tuple[Any, Any]) -> list[dict[str, Any]]:
    return [{"OD (mm)": od, "ID (mm)": inner} for od, inner in rows]


def _starts(errors: list[str]) -> list[str]:
    """Each message up to its second colon: where it is."""
    return [": ".join(error.split(": ")[:2]) for error in errors]


def test_a_bad_tube_does_not_hide_the_rules_across_settings() -> None:
    cloth = f"Laser kit: {kit.field_label('overwrap_cloth_g_m2')}"
    errors = _errors(tubes=_tubes((5, 6), (8, 6)), margin_m=500.0, **CLOTH)
    assert errors[0] == TUBE_WORDS.format(1) and MARGIN_WORDS in errors
    assert _starts(errors) == ["Laser kit: Tube row 1", cloth, "Laser kit: Margin (mm)"]


def test_a_cell_that_is_no_number_does_not_hide_the_rest_and_rows_keep_their_numbers() -> None:
    errors = _errors(tubes=_tubes((None, 6), (8, 6), (5, 6)), rods="x", margin_m=500.0, kerf_m=None)
    assert errors == ["Laser kit: Kerf (mm): enter a number", "Laser kit: Tube row 1: OD (mm) must be a number",
                      "Laser kit: Rod diameters: use numbers in mm separated by commas", TUBE_WORDS.format(3),
                      MARGIN_WORDS]


def test_a_rule_waits_only_for_the_settings_it_reads() -> None:
    blank_bed = _errors(bed_width_m=None, margin_m=500.0, **CLOTH)
    assert _starts(blank_bed) == ["Laser kit: Bed width (mm)", f"Laser kit: {kit.field_label('overwrap_cloth_g_m2')}"]
    # with an unreadable sheet row nobody can say which families are left out
    rows = kit.sheet_rows(DEFAULT_FABRICATION)
    broken = _errors(sheets=[{**rows[0], "Thickness (mm)": None}, *rows[1:]], margin_m=500.0)
    assert broken == ["Laser kit: Sheet row 1: Thickness (mm) must be a number", MARGIN_WORDS]


@pytest.mark.parametrize("edits, place", [
    ({"bed_width_m": 0.0}, "Bed width (mm)"),
    ({"margin_m": -1.0}, "Margin (mm)"),
    ({"overwrap_density_kg_m3": 0.0}, kit.field_label("overwrap_density_kg_m3")),
])
def test_a_rule_waits_for_a_setting_that_is_not_valid_on_its_own(edits: dict[str, Any], place: str) -> None:
    (error,) = _errors(**edits)
    assert error.startswith(f"Laser kit: {place}")


def test_a_wrong_part_family_holds_back_the_family_rule_and_a_wrong_thickness_does_not() -> None:
    first, *others = kit.sheet_rows(DEFAULT_FABRICATION)
    (typo,) = _errors(sheets=[{**first, "Families": "ribz"}, *others])
    assert typo.startswith("Laser kit: Sheet row 1: Families:")
    thin, *missing = _errors(sheets=[{**first, "Thickness (mm)": 0, "Families": others[0]["Families"]}, *others])
    assert thin.startswith("Laser kit: Sheet row 1: Thickness (mm):")
    assert missing and all("must be on exactly one sheet" in error for error in missing)


def test_every_part_family_without_a_sheet_is_named() -> None:
    rows = kit.sheet_rows(DEFAULT_FABRICATION)
    left_out = [family.strip() for family in rows[0]["Families"].split(",")]
    errors = _errors(sheets=rows[1:])
    assert errors == [f"Laser kit: part family '{family}' must be on exactly one sheet, found 0"
                      for family in ALL_FAMILIES if family in left_out] and errors


def test_the_model_still_raises_its_rules_one_at_a_time_in_the_same_order() -> None:
    values = DEFAULT_FABRICATION.model_dump()
    with pytest.raises(ValidationError) as refused:
        FabricationSettings.model_validate({**values, "margin_m": 0.5, "overwrap_cloth_g_m2": 500.0})
    (error,) = refused.value.errors()
    assert error["loc"] == () and "overwrap_cloth_g_m2 (500) must be below the cured layer's" in error["msg"]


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
    assert bed["label"] == "Bed width (mm)" and bed["help"] == "Laser bed width (mm)."
    assert (bed["min"], bed["max"], bed["min_exclusive"], bed["whole"]) == (kit.bounds("bed_width_m")[0],
                                                                            kit.bounds("bed_width_m")[1], True, False)
    assert fields["overwrap_max_layers"]["whole"] is True
    assert [f["key"] for f in form["core"]] == list(kit.CORE_LABELS)


def _errors(**edits: Any) -> list[str]:
    form = kit_form(DEFAULT_FABRICATION).model_dump(by_alias=True)
    changed = {**form, **{k: v for k, v in edits.items() if k in form},
               "values": {**form["values"], **{k: v for k, v in edits.items() if k not in form}}}
    return settings_from_form(KitForm.model_validate(changed), DEFAULT_FABRICATION)[1]


def test_the_margin_rule_speaks_the_forms_unit_and_labels() -> None:
    assert _errors(margin_m=500) == ["Laser kit: Margin (mm): 500 leaves no usable bed: twice the margin must be below "
                                     "the bed's smaller side, Bed height (mm) 400"]
    assert _errors(margin_m=100, bed_width_m=150)[0].endswith("Bed width (mm) 150")


def test_the_cloth_rule_uses_the_forms_labels_and_numbers() -> None:
    cloth, layer, density = (kit.field_label(f"overwrap_{n}") for n in ("cloth_g_m2", "layer_thickness_m",
                                                                         "density_kg_m3"))
    assert _errors(overwrap_cloth_g_m2=500) == [
        f"Laser kit: {cloth}: 500 must be below the cured layer's areal mass, 375 g/m^2 "
        f"({layer} 0.25 x {density} 1500)"]


@pytest.mark.parametrize("part, row, column", [
    ("tubes", {"OD (mm)": -1, "ID (mm)": 0}, "OD (mm)"), ("tubes", {"OD (mm)": 3, "ID (mm)": -1}, "ID (mm)"),
    ("sheets", {"Name": "x", "Thickness (mm)": 0, "Density (kg/m3)": 1, "Families": "rib"}, "Thickness (mm)"),
    ("sheets", {"Name": "x", "Thickness (mm)": 1, "Density (kg/m3)": 0, "Families": "rib"}, "Density (kg/m3)"),
    ("sheets", {"Name": "x", "Thickness (mm)": 1, "Density (kg/m3)": 1, "Families": "zz"}, "Families")])
def test_a_bad_cell_is_named_by_its_column(part: str, row: dict[str, Any], column: str) -> None:
    noun = "Tube" if part == "tubes" else "Sheet"
    assert _errors(**{part: [row]})[0].startswith(f"Laser kit: {noun} row 1: {column}: ")


def test_labels_and_help_hold_no_internal_ruling_codes() -> None:
    for name, field in FabricationSettings.model_fields.items():
        assert not re.search(r"\bR\d+\b", f"{kit.field_label(name)} {field.description}"), name


def test_the_form_states_its_limits() -> None:
    assert build_schema()["fabrication"]["form"]["limits"] == {
        "cell_chars": kit.MAX_CELL_CHARS, "list_chars": kit.MAX_LIST_CHARS, "table_rows": kit.MAX_TABLE_ROWS}


def test_help_names_the_unit_the_form_shows() -> None:
    """The model's descriptions are in metres and pascals; a box in mm must not be explained as one in m."""
    for name in kit.SCALAR_FIELDS:
        assert not {"(m)", "(Pa)"} & set(kit.field_help(name).replace(",", " ").replace(".", " ").split()), name
    assert kit.field_help("glue_fraction") == FabricationSettings.model_fields["glue_fraction"].description


def test_the_streamlit_panel_reuses_the_moved_names() -> None:
    for name in ("SCALAR_FIELDS", "CORE_LABELS", "display_values", "sheet_rows", "tube_rows",
                 "rods_text", "dbox_text", "build_settings", "field_label", "SHEET_HELP", "TUBE_HELP", "RODS_HELP",
                 "DBOX_HELP"):
        assert getattr(fabrication_panel, name) is getattr(kit, name)
    assert fabrication_panel._as_shown is kit.as_shown
    assert (fabrication_panel._bounds, fabrication_panel._step) == (kit.bounds, kit.step)
    assert build_settings is kit.build_settings


def _sheets_with(form: KitForm, **cells: Any) -> KitForm:
    return form.model_copy(update={"sheets": [form.sheets[0].model_copy(update=cells), *form.sheets[1:]]})


# ------------------------------------------------------------------------------------------ fix round 1 ---
def test_a_value_that_overflows_on_conversion_is_refused_and_accepted_ones_survive_json() -> None:
    name = "sigma_allow_pa"
    settings, errors = settings_from_form(_edit(DEFAULT_FABRICATION, **{name: 1e305}), DEFAULT_FABRICATION)
    assert settings is None and errors == [f"Laser kit: {kit.field_label(name)}: number is too large"]
    for values in ({name: 1e290}, {"bed_width_m": 500.0, "kerf_m": 0.2}):
        accepted, errors = settings_from_form(_edit(DEFAULT_FABRICATION, **values), DEFAULT_FABRICATION)
        assert errors == [] and accepted is not None
        assert FabricationSettings.model_validate_json(accepted.model_dump_json()) == accepted


def test_a_table_cell_that_is_not_finite_is_refused() -> None:
    rows = kit.sheet_rows(DEFAULT_FABRICATION)
    rows[0][kit.DENSITY_COLUMN] = float("inf")
    settings, errors = build_settings(kit.display_values(DEFAULT_FABRICATION), rows,
                                      kit.tube_rows(DEFAULT_FABRICATION), "3", "1")
    assert settings is None and errors == ["Laser kit: Sheet row 1: Density (kg/m3) must be a number"]


def test_form_numbers_must_be_json_numbers() -> None:
    good = json.loads(kit_form(DEFAULT_FABRICATION).model_dump_json(by_alias=True))
    assert KitForm.model_validate_json(json.dumps({**good, "values": {**good["values"], "bed_width_m": 500}}))
    for bad in (True, "500"):
        for form in ({**good, "values": {**good["values"], "bed_width_m": bad}},
                     {**good, "sheets": [{**good["sheets"][0], "Density (kg/m3)": bad}]},
                     {**good, "tubes": [{**good["tubes"][0], "OD (mm)": bad}]}):
            with pytest.raises(ValidationError):
                KitForm.model_validate_json(json.dumps(form))


def test_settings_differ_exactly_when_the_diff_has_rows() -> None:
    sheet = DEFAULT_FABRICATION.sheets[0]
    edits = [{"kerf_m": 0.00021}, {"sheets": (sheet.model_copy(update={"density_kg_m3": 680.0001}),
                                              *DEFAULT_FABRICATION.sheets[1:])},
             {"rods_m": (0.003, 0.004, 0.005, 0.006, 0.0080001)}, {"dbox_sheet_thickness_m": (0.0010000001,)},
             {"tubes": (DEFAULT_FABRICATION.tubes[0].model_copy(update={"od_m": 0.0200001}),
                        *DEFAULT_FABRICATION.tubes[1:])}, {}]
    for edit in edits:
        new = DEFAULT_FABRICATION.model_copy(update=edit)
        assert (new != DEFAULT_FABRICATION) == bool(kit_diff(DEFAULT_FABRICATION, new)), edit


def test_editing_one_rod_keeps_the_others_exact() -> None:
    parent = DEFAULT_FABRICATION.model_copy(update={"rods_m": (0.003123456789, 0.004),
                                                    "dbox_sheet_thickness_m": (0.0010000001, 0.002)})
    form = kit_form(parent)
    assert form.rods == "3.123456789, 4" and form.dbox == "1.0000001, 2"
    edited, errors = settings_from_form(form.model_copy(update={"rods": "3.123456789, 5", "dbox": "1.0000001, 3"}),
                                        parent)
    assert errors == [] and edited is not None
    assert edited.rods_m == (0.003123456789, 0.005) and edited.dbox_sheet_thickness_m == (0.0010000001, 0.003)
    assert kit_diff(parent, edited) == [("Rods", "2 entries", "2 entries: added 5 mm; removed 4 mm"),
                                        ("D-box sheets", "2 entries", "2 entries: added 3 mm; removed 2 mm")]


def test_rows_are_accepted_only_by_their_column_names() -> None:
    good = json.loads(kit_form(DEFAULT_FABRICATION).model_dump_json(by_alias=True))
    named = {"name": "x", "thickness": 3.0, "density": 680.0, "families": "rib"}
    with pytest.raises(ValidationError):
        KitForm.model_validate({**good, "sheets": [named]})
    with pytest.raises(ValidationError):
        KitForm.model_validate({**good, "tubes": [{"od": 1.0, "id": 0.5}]})


@pytest.mark.parametrize("name", ["a\nb", "=cmd", "  =1+1", "tab\tname", "nul\x00", "bell\x07"])
def test_stock_names_with_control_characters_or_a_leading_equals_are_refused(name: str) -> None:
    form = _sheets_with(kit_form(DEFAULT_FABRICATION), name=name)
    settings, errors = settings_from_form(form, DEFAULT_FABRICATION)
    assert settings is None and len(errors) == 1 and errors[0].startswith("Laser kit: Sheet row 1: Name must not")


@pytest.mark.parametrize("name", ["+/-45 cloth", "-x", "Birch ply 3 mm"])
def test_other_leading_signs_stay_allowed(name: str) -> None:
    settings, errors = settings_from_form(_sheets_with(kit_form(DEFAULT_FABRICATION), name=name), DEFAULT_FABRICATION)
    assert errors == [] and settings is not None and settings.sheets[0].name == name


# ------------------------------------------------------------------------------------------ fix round 2 ---
THIRD = 0.0254 / 3  # 8.46666666667 mm in the panel, but more digits than it shows
LONG_PARENT = DEFAULT_FABRICATION.model_copy(update={
    "rods_m": (THIRD, 0.004), "dbox_sheet_thickness_m": (0.002, THIRD),  # sorted, as the model keeps it
    "sheets": (DEFAULT_FABRICATION.sheets[0].model_copy(update={"thickness_m": THIRD}),
               *DEFAULT_FABRICATION.sheets[1:]),
    "tubes": (DEFAULT_FABRICATION.tubes[0].model_copy(update={"od_m": THIRD, "id_m": THIRD / 2}),)})


def _differs_exactly_with_the_diff(edited: FabricationSettings) -> None:
    assert (edited != LONG_PARENT) == bool(kit_diff(LONG_PARENT, edited))


@pytest.mark.parametrize("other", ["5", "5, 6", "", "7, 8"])
@pytest.mark.parametrize("long_first", [True, False])
@pytest.mark.parametrize("field", ["rods", "dbox"])
def test_a_long_entry_keeps_its_exact_value_when_the_list_is_edited(field: str, long_first: bool, other: str) -> None:
    """Entries edited, added, removed or reordered around the long one."""
    long = "8.46666666667"
    text = ", ".join(part for part in ((long, other) if long_first else (other, long)) if part)
    edited, errors = settings_from_form(kit_form(LONG_PARENT).model_copy(update={field: text}), LONG_PARENT)
    assert errors == [] and edited is not None
    values = edited.rods_m if field == "rods" else edited.dbox_sheet_thickness_m
    assert THIRD in values and len(values) == 1 + len([x for x in other.split(",") if x])
    _differs_exactly_with_the_diff(edited)


def test_a_repeated_long_entry_is_still_a_duplicate() -> None:
    edited, errors = settings_from_form(kit_form(LONG_PARENT).model_copy(update={"rods": "8.46666666667, 8.46666666667"}),
                                        LONG_PARENT)
    assert edited is None and errors


def test_editing_one_rod_changes_only_that_entry() -> None:
    form = kit_form(LONG_PARENT)
    edited, _ = settings_from_form(form.model_copy(update={"rods": "8.46666666667, 5"}), LONG_PARENT)
    assert edited is not None and edited.rods_m == (THIRD, 0.005)
    assert kit_diff(LONG_PARENT, edited) == [("Rods", "2 entries", "2 entries: added 5 mm; removed 4 mm")]


def test_a_long_table_cell_keeps_its_exact_value_when_another_cell_is_edited() -> None:
    form = kit_form(LONG_PARENT)
    edited, errors = settings_from_form(_sheets_with(form, density=700.0), LONG_PARENT)
    assert errors == [] and edited is not None and edited.sheets[0].thickness_m == THIRD
    assert [row[0] for row in kit_diff(LONG_PARENT, edited)] == ["Sheets"]
    tube = form.tubes[0].model_copy(update={"id": 1.0})
    again, errors = settings_from_form(form.model_copy(update={"tubes": [tube]}), LONG_PARENT)
    assert errors == [] and again is not None and again.tubes[0].od_m == THIRD and again.tubes[0].id_m == 0.001
    for result in (edited, again):
        _differs_exactly_with_the_diff(result)
    other, _ = settings_from_form(_sheets_with(form, name="Renamed"), LONG_PARENT)
    assert other is not None and other.sheets[0].thickness_m == THIRD


# ------------------------------------------------------------------------------- an inherited kit is not checked ---
def _sheet_named(name: str) -> FabricationSettings:
    first, *rest = DEFAULT_FABRICATION.sheets
    return DEFAULT_FABRICATION.model_copy(update={"sheets": (first.model_copy(update={"name": name}), *rest)})


@pytest.mark.parametrize("name", ["=cmd", " Birch", "a\nb", ""])
def test_an_untouched_kit_is_inherited_even_when_the_form_refuses_a_name(name: str) -> None:
    base = _sheet_named(name)
    form = kit_form(base)
    assert settings_from_form(form, base) == (base, [])
    retyped = form.model_copy(update={"rods": form.rods.replace(", ", "  ") + ",",
                                      "tubes": [*form.tubes, TubeRow()]})
    assert settings_from_form(retyped, base) == (base, [])  # the page calls this "as in the run" too


def test_the_forms_checks_apply_to_an_edited_kit() -> None:
    base = _sheet_named("=cmd")
    settings, errors = settings_from_form(_edit(base, bed_width_m=500), base)
    assert settings is None and errors == ["Laser kit: Sheet row 1: Name must not start with '='"]


TOO_MANY_TUBES = DEFAULT_FABRICATION.model_copy(update={
    "tubes": tuple(TubeStock(od_m=(60 + i) / 1e4, id_m=0.004) for i in range(101))})
TOO_MANY_RODS = DEFAULT_FABRICATION.model_copy(update={"rods_m": tuple(0.003 + i * 1e-6 for i in range(200))})


@pytest.mark.parametrize("settings, fits", [(DEFAULT_FABRICATION, True), (TOO_MANY_TUBES, False),
                                            (TOO_MANY_RODS, False), (_sheet_named("x" * 201), False)])
def test_a_kit_the_form_cannot_hold_has_no_form(settings: FabricationSettings, fits: bool) -> None:
    assert fitting_form(settings) == (kit_form(settings) if fits else None)
