"""Sizing on its own model items reproduces the model to the in-loop balance's tolerance (rebaseline fixes 2,
item (q)).

The Raptor EPP pusher re-sized on its own model items (a BuiltMass of its EPP wing, tail and blocks and its pod)
lands 7.9e-8 off the model's MTOW. Nothing is lost between them: each pass keeps the neutral point it was sized on
while the one found on its geometry is within `balance.BALANCE_REFRESH_TOL_MAC` (0.005 MAC), and that sized-on point
comes from each run's own path (its seed evaluation), so the two runs settle on neutral points 7e-6 MAC apart (CG,
tail and wiring follow). With that tolerance tightened to 1e-9 MAC the two agree to 1.6e-11.
"""

import pytest

from src.schemas.assumptions import DEFAULT_ASSUMPTIONS
from src.tools.sizing import balance
from src.tools.sizing.built_mass import BuiltMass
from src.tools.sizing.mission_solver import EPP_STRUCTURE_KEYS, size_aircraft
from src.tools.sizing.pod_record import sized_pod
from tests.reference_designs import RAPTOR_EPP_HAND, RAPTOR_EPP_PUSHER_RATING_MS, rated

TIGHT_BALANCE_TOL_MAC: float = 1e-9


def test_the_built_path_reproduces_the_model_when_the_balance_settles_tightly(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(balance, "BALANCE_REFRESH_TOL_MAC", TIGHT_BALANCE_TOL_MAC)
    knobs = rated(RAPTOR_EPP_PUSHER_RATING_MS)
    model = size_aircraft(RAPTOR_EPP_HAND, knobs)
    built = BuiltMass({key: model.empty_mass_breakdown[key] for key in EPP_STRUCTURE_KEYS}, sized_pod(model),
                      model.fuselage_diameter_m)
    on_kit = size_aircraft(RAPTOR_EPP_HAND, knobs, DEFAULT_ASSUMPTIONS, built)
    assert on_kit.mtow_kg == pytest.approx(model.mtow_kg, rel=1e-9)
