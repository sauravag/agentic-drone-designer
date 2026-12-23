"""Which options of a run can be used: the one check for options.json, explore.json and a live explorer result.

A file may be damaged or hand-edited. One bad option must not stop its run from opening (NaN, a lone surrogate or very
deep nesting breaks the run's JSON), nor be shown on one part of the page and not on another. No Streamlit here.
"""
import json
import math
from typing import Any, Final, Mapping, Sequence

from pydantic_core import to_jsonable_python

from src.schemas.changes import ChangeSet
from src.ui.option_text import card_detail, readable_change, savings_suffix

# Input limits, not engineering figures: the explorer has nine levers, so it never writes more options than that.
MAX_OPTIONS: Final[int] = 100  # read from one file; the rest is ignored
OPTIONS_MAX_BYTES: Final[int] = 1024 * 1024  # about ten options of 2 KB each: anything near this is not one of ours
NAMED_SKIPS: Final[int] = 5  # skipped options a log line names
# pydantic refuses to serialise beyond about 254 levels, counted from the top of the response (or design.json) that
# holds the option, so the option is checked this much deeper than it is.
NESTING_MARGIN: Final[int] = 16
# What the check and the text builders raise on a damaged option (a huge integer overflows; deep nesting recurses).
DAMAGED: Final[tuple[type[Exception], ...]] = (KeyError, TypeError, ValueError, AttributeError, OverflowError,
                                               RecursionError)


def _check_sendable(option: Any) -> None:
    """Raise unless a JSON response can hold the option: no NaN or infinity, no lone surrogate, no deep nesting."""
    json.dumps(option, allow_nan=False, ensure_ascii=False).encode("utf-8")
    nested: Any = option
    for _ in range(NESTING_MARGIN):
        nested = [nested]
    to_jsonable_python(nested)


def checked_change(option: Mapping[str, Any]) -> ChangeSet:
    """The change of a usable option; raises one of DAMAGED for any other. A usable option can be sent as JSON, says
    whether it closes, and has what its text states: a closing one its mass, any other its reason."""
    _check_sendable(option)
    if not isinstance(option["closes"], bool):
        raise TypeError("closes is not true or false")
    result = option["result"]
    if option["closes"]:
        mass = result["mtow_kg"]
        if isinstance(mass, bool) or not math.isfinite(mass):
            raise TypeError("mtow_kg is not a number")
        card_detail(option)
        savings_suffix(option, saving=True)
    elif not isinstance(result["reason"], str):
        raise TypeError("reason is not text")
    change = readable_change(option)
    if change is None:
        raise ValueError("the change does not validate")
    return change


def is_usable(option: Mapping[str, Any]) -> bool:
    try:
        checked_change(option)
    except DAMAGED:
        return False
    return True


def skips_text(skipped: Sequence[tuple[int, Exception]], total: int) -> str:
    """'3 of 9: 0 (KeyError), 4 (TypeError), 7 (KeyError)', naming the first NAMED_SKIPS only."""
    named = ", ".join(f"{index} ({type(exc).__name__})" for index, exc in skipped[:NAMED_SKIPS])
    return f"{len(skipped)} of {total}: {named}{', …' if len(skipped) > NAMED_SKIPS else ''}"


def usable_options(raw: Sequence[Any]) -> tuple[tuple[dict[str, Any], ...], str]:
    """The usable options among the first MAX_OPTIONS of a file's list, and what was left out ('' for nothing)."""
    kept: list[dict[str, Any]] = []
    skipped: list[tuple[int, Exception]] = []
    for index, option in enumerate(raw[:MAX_OPTIONS]):
        try:
            checked_change(option)
        except DAMAGED as exc:
            skipped.append((index, exc))
        else:
            kept.append(option)
    problems = [skips_text(skipped, len(raw))] if skipped else []
    if len(raw) > MAX_OPTIONS:
        problems.append(f"{len(raw)} options, and only the first {MAX_OPTIONS} are read")
    return tuple(kept), "; ".join(problems)
