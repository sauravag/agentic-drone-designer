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


@pytest.mark.parametrize("name", PINNED)
def test_the_installed_version_is_the_pinned_one(name: str) -> None:
    try:
        installed = metadata.version(name)
    except metadata.PackageNotFoundError:
        pytest.skip(f"{name} is not installed here")
    pinned = _pins()[name]
    assert installed == pinned, (
        f"{name} {installed} is installed, and the design's figures are made with {pinned} (pyproject.toml, the Docker "
        f"image's version): update this environment, e.g. pip install '{name}=={pinned}', or run in the image")
