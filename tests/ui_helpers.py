"""Helpers shared by the AppTest-driven UI test modules."""
from typing import Any


def quick(at: Any) -> None:
    """Pick the quick check (sizing + parts only) when the depth radio is live; on the host it already is."""
    depth = at.radio(key="run_depth")
    if not depth.disabled:
        depth.set_value("quick")
