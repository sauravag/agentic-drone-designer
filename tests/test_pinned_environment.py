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


UNLOCKED: Final[frozenset[str]] = frozenset({  # the lock header's "not in the lock, by design"
    "pip", "setuptools", "wheel", "isr-forge", "degen-geom", "openvsp", "openvsp-config", "utilities", "vsp-airfoils"})


def _norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def test_what_is_installed_is_the_lock_both_ways() -> None:
    """In the image (the lock's own environment): every installed distribution is in the lock at its version, and every
    lock entry is installed (security review, 2026-12-28: an unexpected package must not appear silently). The Mac
    venv is held to the direct pins only (the test above): it also carries tools other sessions installed, and two
    entries differ by platform (lib3mf for py-lib3mf; no cmake), listed in the Task 13p report."""
    if not Path("/.dockerenv").exists():
        pytest.skip("the lock is the Docker image's environment; checked both ways there")
    lock = {_norm(name): version for name, version in (
        line.split("==", 1) for line in (ROOT / "requirements.lock").read_text().splitlines()
        if "==" in line and not line.startswith("#"))}
    installed = {_norm(d.metadata["Name"]): d.version for d in metadata.distributions()}
    extra = sorted(f"{name} {version}" for name, version in installed.items()
                   if name not in UNLOCKED and lock.get(name) != version)
    missing = sorted(f"{name} {version}" for name, version in lock.items() if installed.get(name) != version)
    assert not extra, f"installed but not in requirements.lock at that version: {'; '.join(extra)}"
    assert not missing, f"in requirements.lock but not installed at that version: {'; '.join(missing)}"


def test_every_base_image_is_pinned_by_digest() -> None:
    """Review 13p-b, M3: a tag can move; a digest cannot (stages built from another stage name no image)."""
    stages = {line.split()[-1] for line in (ROOT / "Dockerfile").read_text().splitlines()
              if line.startswith("FROM ") and " AS " in line}
    images = [line.split()[-3] for line in (ROOT / "Dockerfile").read_text().splitlines() if line.startswith("FROM ")]
    unpinned = [image for image in images if image not in stages and "@sha256:" not in image]
    assert not unpinned, f"base images without a digest: {unpinned}"


def test_the_build_stage_s_own_packages_are_pinned() -> None:
    """ArduPilot's empy and future are not in the runtime, so not in the lock: they are pinned where installed."""
    dockerfile = (ROOT / "Dockerfile").read_text()
    assert '"empy==3.3.4" "future==1.0.0"' in dockerfile
