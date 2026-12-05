"""Limit messages never print a value that breaks a limit as equal to it, nor on its wrong side (ruling K-52)."""

import pytest

pytest.importorskip("build123d")

from src.tools.fabrication.crutch_rails import rail_refusal  # noqa: E402
from src.tools.fabrication.limit_text import limit_texts  # noqa: E402


@pytest.mark.parametrize(("value", "limit", "decimals", "limit_decimals", "texts"), [
    (7.96, 8.0, 1, 0, ("7.96", "8")),  # under: one decimal would read 8.0
    (0.9, 8.0, 1, 0, ("0.9", "8")),  # clear of the limit: the usual formats
    (10.02, 10.0, 1, 1, ("10.02", "10.0")),  # over: one decimal would read 10.0
    (53.6, 54.0, 0, 0, ("53.6", "54")),  # whole millimetres would read 54
    (54.1, 54.4, 0, 0, ("54", "54.4")),  # the limit itself needs a decimal: 54.1 is not under 54
    (7.9996, 8.0, 1, 0, ("7.9996", "8")),
])
def test_value_past_its_limit_never_reads_as_the_limit(value, limit, decimals, limit_decimals, texts) -> None:
    assert limit_texts(value, limit, decimals, limit_decimals) == texts


def test_rail_refusal_prints_a_rail_just_under_the_minimum() -> None:
    assert str(rail_refusal("payload", 0.00796, 0.008)) == (
        "C-1: a side rail beside the payload is 7.96 mm wide, under the 8 mm crutch rail minimum")
