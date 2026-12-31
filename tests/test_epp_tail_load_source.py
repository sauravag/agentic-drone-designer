"""The EPP tail spar's gust load: the kit's is the load sizing booked on its settled design (rebaseline fixes 2,
item (p)).

Sizing and the kit build the tail panel inputs through one function (`epp_mass.tail_panel_inputs`, on the wing's gust
basis and the foam's speeds). The kit reads them from the sizing record. Sizing's last tail selection is not its
settled design's: after the design settles, the bus closure and the one-string-fewer step size other candidates
(g1_epp_hand at 9.0 m/s: about 3 600 evaluations after the settled one, the last at 2.067 kg where the design is
2.215 kg). So the booked load is the one evaluated on the settled design's own wing (its wing area, bit for bit).
"""

import pytest

from src.schemas.fabrication import DEFAULT_FABRICATION as SETTINGS
from src.schemas.knobs import GUST_RATING_KEY
from src.tools.fabrication import epp_kit
from src.tools.sizing import epp_mass
from src.tools.sizing.mission_solver import size_aircraft
from tests.reference_designs import CASES, G1_EPP_HAND_GUST_RATING_MS


def test_the_kit_takes_the_tail_load_sizing_booked_on_its_settled_wing(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[float, float]] = []
    real = epp_mass.tail_panel_inputs

    def spy(surface, foam, wing, settings, *args, **kwargs) -> object:  # type: ignore[no-untyped-def]
        panel = real(surface, foam, wing, settings, *args, **kwargs)
        calls.append((wing.wing_area_m2, panel.load_n))
        return panel
    monkeypatch.setattr(epp_mass, "tail_panel_inputs", spy)
    monkeypatch.setattr(epp_kit, "tail_panel_inputs", spy)
    sizing = size_aircraft(CASES["g1_epp_hand"], {GUST_RATING_KEY: G1_EPP_HAND_GUST_RATING_MS})
    surfaces = len(sizing.tail_surfaces)
    booked = [load for area, load in calls if area == sizing.wing_area_m2][-surfaces:]
    assert calls[-1][0] != sizing.wing_area_m2  # sizing's last selection is another candidate's
    calls.clear()
    epp_kit.epp_tail_spars(sizing, SETTINGS)
    assert len(booked) == surfaces and [load for _, load in calls] == booked
