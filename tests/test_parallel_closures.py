"""Task 13n fix round 1 (I2, M5): real closures on the shared worker pool are byte for byte the sequential ones.

g1's closure exercises the tail-boom tubes' kits built ahead (10 kits, all refused for the nose); g1_hand's exercises
the round pod's search looked ahead. Both run at once, from two threads, on one shared pool of 4 workers (as the
API's design and side pools can), and each is compared with its own 1-worker closure. About 60-90 s.
"""

import json
import threading
from pathlib import Path
from typing import Any, Final

import pytest

from src.schemas.assumptions import DEFAULT_ASSUMPTIONS
from src.schemas.fabrication import DEFAULT_FABRICATION
from tests.reference_designs import CASES, DESIGN_KNOBS

AT_ONCE: Final[tuple[str, ...]] = ("g1", "g1_hand")
POOL_WORKERS: Final[str] = "4"


def _closed_dump(case: str, db_path: Path) -> str:
    """One closure run afresh (not from any cache), as canonical JSON: sizing, BOM, notes, passes and built ledger;
    a refusal is part of the result."""
    from src.tools import parallel
    from src.tools.as_built import closure
    from src.tools.fabrication.closure_kit import forget_kits

    inputs = closure._Inputs(CASES[case], dict(DESIGN_KNOBS.get(case, {})), DEFAULT_ASSUMPTIONS,
                             DEFAULT_FABRICATION, db_path)
    record: dict[str, Any]
    try:
        with closure.closure_scope(), parallel.pool_scope():
            closed = closure._close(inputs)
        record = {"sizing": json.loads(closed.sizing.model_dump_json()), "bom": json.loads(closed.bom.model_dump_json()),
                  "notes": list(closed.notes), "passes": closed.passes,
                  "built": None if closed.built is None else dict(closed.built.items)}
    except Exception as exc:  # noqa: BLE001 - a refusal is part of the result
        record = {"error": f"{type(exc).__name__}: {exc}"}
    finally:
        forget_kits()
    return json.dumps(record, sort_keys=True)


def test_two_real_closures_at_once_on_the_shared_pool_are_the_sequential_ones(monkeypatch, catalog) -> None:  # type: ignore[no-untyped-def]
    from src.tools import parallel

    monkeypatch.setenv(parallel.WORKERS_ENV, POOL_WORKERS)
    looked_ahead: dict[str, str] = {}
    pools: list[object] = []

    def close(case: str) -> None:
        looked_ahead[case] = _closed_dump(case, catalog)
        pools.append(parallel.shared_pool())

    threads = [threading.Thread(target=close, args=(case,)) for case in AT_ONCE]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len({id(pool) for pool in pools}) == 1 and pools[0] is not None  # one pool served both

    monkeypatch.setenv(parallel.WORKERS_ENV, "1")
    for case in AT_ONCE:
        sequential = _closed_dump(case, catalog)
        assert looked_ahead[case] == sequential, f"{case}: the closure on the pool differs from the sequential one"


# g1_hand has no pod search since Task 16 (a round pod gets no kit; its closure runs once on the model estimate), so
# only g1's closure puts work on the pool; g1_hand stays in AT_ONCE as the second closure run at the same time
@pytest.mark.parametrize("case", ["g1"])
def test_the_look_aheads_are_used_by_these_closures(monkeypatch, catalog, case) -> None:  # type: ignore[no-untyped-def]
    """The comparison above means something only if the pool did the work: g1 builds tube kits ahead."""
    from src.tools import parallel
    from src.tools.fabrication import closure_kit, search_ahead

    used: list[str] = []
    real = parallel.outcomes_in_order

    def counted(fn, args):  # type: ignore[no-untyped-def]
        items = list(args)
        used.append(getattr(fn, "func", fn).__name__)
        return real(fn, items)

    monkeypatch.setattr(search_ahead, "outcomes_in_order", counted)
    monkeypatch.setattr(closure_kit, "outcomes_in_order", counted)
    monkeypatch.setenv(parallel.WORKERS_ENV, POOL_WORKERS)
    _closed_dump(case, catalog)
    assert "_refusal_on_tube" in used
