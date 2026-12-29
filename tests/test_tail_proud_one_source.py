"""The build sheet's figure for how far a flat tail spar's slanting end stands proud of the other half's root rib has
one source: the rib as it is built (`tail_clash.end_proud_m`), never the spar's lean alone (rb-tail, 2026-12-29).

The lean-only figure ignores the tilt the panel's turn gives the rib's face: on g1's contents design with its wing
x 1.10 it gives 0.1248 mm against the part's 0.1252 (0.12 against 0.13 on the sheet). The note took it whenever it
was handed no kit; its only caller (`tail_hold.with_tail`) hands it one, so the kit is now required."""

import dataclasses
import inspect

import pytest

pytest.importorskip("build123d")

from src.schemas.fabrication import DEFAULT_FABRICATION as S  # noqa: E402
from src.tools.fabrication import tail_words  # noqa: E402
from src.tools.fabrication.tail_clash import end_proud_m  # noqa: E402
from src.tools.fabrication.tail_measure import tail_holds  # noqa: E402
from tests.pod_fixtures import flat_kit  # noqa: E402


@pytest.mark.parametrize("function", [tail_words.tail_note, tail_words._push_words, tail_words._proud_m])
def test_the_note_cannot_be_written_without_the_kit(function):
    kit = inspect.signature(function).parameters["kit"]
    assert kit.default is inspect.Parameter.empty
    assert "Optional" not in str(kit.annotation)


def test_the_figure_is_the_ribs_own_and_without_that_rib_there_is_none():
    built = flat_kit("g1_hand")
    holds, _ = tail_holds(built.kit, built.layout, S)
    parts = {p.label: p for p in built.kit.parts}
    by_name = {at.name: at for at in holds}
    for name, rib in (("HL", "HR-01"), ("HR", "HL-01")):
        assert tail_words._proud_m(by_name[name], holds, built.kit) == end_proud_m(by_name[name].spar, parts[rib])
    without = dataclasses.replace(built.kit, parts=tuple(p for p in built.kit.parts if p.label != "HR-01"))
    with pytest.raises(ValueError, match="HR-01"):
        tail_words._proud_m(by_name["HL"], holds, without)
