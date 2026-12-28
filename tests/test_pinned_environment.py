"""The packages whose versions feed the design's numbers are pinned to the Docker image's (the reference environment,
ruling of 2026-12-28, Task 13p): the dev venv's AeroSandbox 4.2.10 / NeuralFoil 0.3.3 against the image's 4.6.1 /
0.4.9 gave g1 a different pack (EVE 50E 3.972 kg on the venv, Molicel P50B 3.961 kg in the image). A stale
environment fails here in plain words instead of giving other figures silently."""

import re
import tomllib
from importlib import metadata
from pathlib import Path
from typing import Final

import pytest

ROOT: Final[Path] = Path(__file__).resolve().parents[1]
PINNED: Final[tuple[str, ...]] = ("aerosandbox", "neuralfoil", "numpy", "scipy", "casadi", "build123d")


def _pins() -> dict[str, str]:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    specs = [*project["dependencies"], *(d for group in project["optional-dependencies"].values() for d in group)]
    found = {}
    for spec in specs:
        match = re.fullmatch(r"([A-Za-z0-9_.-]+)==([0-9.]+)", spec.split(";")[0].strip())
        if match:
            found[match.group(1).lower()] = match.group(2)
    return found


def test_the_packages_that_feed_the_numbers_are_pinned_exactly() -> None:
    assert set(PINNED) <= set(_pins()), f"pyproject.toml pins {sorted(_pins())}; it must pin {PINNED} exactly"
    assert _pins()["aerosandbox"] == "4.6.1" and _pins()["neuralfoil"] == "0.4.9"


def test_the_dockerfile_installs_numpy_at_the_pin_before_the_rest() -> None:
    """NumPy goes in before OpenVSP is built (its configure step needs it), ahead of the pyproject install."""
    dockerfile = (ROOT / "Dockerfile").read_text()
    assert f'pip install --no-cache-dir "numpy=={_pins()["numpy"]}"' in dockerfile


def test_every_direct_dependency_is_pinned_exactly() -> None:
    """Ruling of 2026-12-28 (the user: "pin the right version for every dependency"): no range in pyproject."""
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    specs = [*project["dependencies"], *(d for group in project["optional-dependencies"].values() for d in group)]
    assert not [spec for spec in specs if "==" not in spec], "every direct dependency needs an exact == pin"


def test_the_installed_direct_dependencies_are_the_pinned_ones() -> None:
    wrong = []
    for name, pinned in sorted(_pins().items()):
        try:
            installed = metadata.version(name)
        except metadata.PackageNotFoundError:
            continue  # an extra this environment does not install
        if installed != pinned:
            wrong.append(f"{name} {installed} installed, {pinned} pinned")
    assert not wrong, ("this environment is not the image's (pyproject.toml, requirements.lock): " + "; ".join(wrong)
                       + ". Install with: pip install -c requirements.lock -e '.[physics,agent,ui,dev,report,api]'")


def test_the_lock_holds_every_direct_pin() -> None:
    lock = dict(line.lower().split("==", 1) for line in (ROOT / "requirements.lock").read_text().splitlines()
                if "==" in line and not line.startswith("#"))
    assert {name: pin for name, pin in _pins().items() if lock.get(name) != pin} == {}
