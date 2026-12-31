"""The page tells the rules between fields from a field's own errors by the server's words, and drops a rule's mark when
a field the rule reads changes (web/src/sheet/sheetRules.ts). Both are pinned here to the server's rules."""
import itertools
import re
from pathlib import Path
from typing import Any, Final

from src.api.errors import ApiError
from src.api.rule_words import worded_rule
from src.api.run_service import RunRequest, build_spec
from src.schemas.requirements import REQUIREMENT_RULES, FieldRule
from src.ui import form_choices
from tests.reference_designs import G1_ELECTRIC_FW
from src.ui.plain_labels import FIELD_LABELS
from src.ui.presenters import form_defaults

SOURCE: Final[Path] = Path(__file__).resolve().parent.parent / "web" / "src" / "sheet" / "sheetRules.ts"
TEXT: Final[str] = SOURCE.read_text(encoding="utf-8")
SHEET: Final[dict[str, Any]] = form_defaults(G1_ELECTRIC_FW)
LAYOUTS: Final[tuple[str, ...]] = ("pod_boom_tractor", "single_boom_vtail_pusher", "twin_boom_htail_pusher",
                                   "flying_wing")
CHOICES: Final[dict[str, tuple[Any, ...]]] = {
    "airframe_topology": tuple(form_choices.AIRFRAMES), "launch_method": tuple(form_choices.LAUNCHES),
    "runway_available": (True, False), "wing_material": ("built_up", "epp"), "airframe_layout": LAYOUTS,
    "group_constraint": ("auto", 1)}


def _web_rules() -> list[tuple[str, str]]:
    return re.findall(r'field: "(\w+)", says: "([^"]+)"', TEXT)


def _sheets() -> list[dict[str, Any]]:
    """Every combination of the choices the rules read, and one sheet for each rule between numbers."""
    combinations = [dict(zip(CHOICES, values)) for values in itertools.product(*CHOICES.values())]
    return [{**SHEET, **edits} for edits in [*combinations, {"design_wind_ms": 20.0}, {"takeoff_altitude_m": 600.0}]]


def _puts(rule: FieldRule, field: str, says: str) -> bool:
    """Whether the server ever puts `rule` on `field` in words that hold `says`."""
    messages = ((rule.broken(sheet), sheet) for sheet in _sheets())
    worded = (worded_rule(message, sheet) for message, sheet in messages if message is not None)
    return any(found is not None and found[0] == field and says in found[1] for found in worded)


def _errors(edits: dict[str, Any]) -> list[tuple[str, str]]:
    """(field, words) of what POST /api/runs would refuse."""
    fields = {label: name for name, label in FIELD_LABELS.items()}
    try:
        build_spec(RunRequest(requirements={**SHEET, **edits}, depth="quick"), False, False)
    except ApiError as exc:
        return [(fields[label], words) for label, _, words in (error.partition(": ") for error in exc.field_errors)]
    return []


def _refusals() -> set[tuple[str, str]]:
    return {error for sheet in _sheets() for error in _errors(sheet)}


def test_the_page_knows_every_rule_between_fields_by_its_words():
    rules = _web_rules()
    refusals = _refusals()
    for field, words in refusals:
        assert any(field == rule_field and says in words for rule_field, says in rules), (field, words)
    for rule_field, says in rules:
        assert any(field == rule_field and says in words for field, words in refusals), (rule_field, says)


def test_a_rules_mark_waits_on_the_fields_the_rule_reads():
    constants = dict(re.findall(r'const (\w+) = \[([^\]]+)\]', TEXT))
    web = {(field, says): frozenset(re.findall(r'"(\w+)"', constants.get(reads, reads)))
           for field, says, reads in re.findall(r'field: "(\w+)", says: "([^"]+)",\s*reads: (\w+|\[[^\]]+\])', TEXT)}
    assert set(web) == set(_web_rules())
    for (field, says), reads in web.items():
        assert {frozenset(rule.reads) for rule in REQUIREMENT_RULES if _puts(rule, field, says)} == {reads}


def test_a_fields_own_errors_are_not_taken_for_a_rule():
    own = [("design_wind_ms", 99), ("takeoff_altitude_m", 9999), ("launch_method", "x"), ("airframe_layout", "x"),
           ("wing_material", "x")]
    for name, value in own:
        (field, words), = _errors({name: value})  # the rules that read it wait until it is valid
        assert field == name and words.startswith("Input should be")
        assert not any(field == rule_field and says in words for rule_field, says in _web_rules())
