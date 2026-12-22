"""The Docker image must ship every data directory the app reads at runtime.

The Docker test suite mounts the repo over /app, so a data folder missing from the image's
COPY lines never fails a test there; this static check is what catches it.
"""

from pathlib import Path
from typing import Final

REPO_ROOT: Final[Path] = Path(__file__).resolve().parents[1]
RUNTIME_DATA_DIRS: Final[tuple[str, ...]] = ("data/airfoils", "data/prices", "docs/images/references")


def test_dockerfile_copies_every_runtime_data_dir() -> None:
    dockerfile: str = (REPO_ROOT / "Dockerfile").read_text()
    for data_dir in RUNTIME_DATA_DIRS:
        assert f"COPY {data_dir} ./{data_dir}" in dockerfile, data_dir


def test_runtime_data_dirs_are_tracked_in_the_repo() -> None:
    for data_dir in RUNTIME_DATA_DIRS:
        assert (REPO_ROOT / data_dir).is_dir(), data_dir
