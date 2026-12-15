"""The API and the modules it shares with the Streamlit app never import streamlit."""
import subprocess
import sys
from pathlib import Path
from typing import Final

import pytest

REPO_ROOT: Final[Path] = Path(__file__).resolve().parents[1]
STREAMLIT_FREE: list[str] = ["src.api.app"]  # each later task appends its new modules here


@pytest.mark.parametrize("module", STREAMLIT_FREE)
def test_module_never_imports_streamlit(module: str) -> None:
    code = f"import sys, {module}; assert 'streamlit' not in sys.modules"
    assert subprocess.run([sys.executable, "-c", code], cwd=REPO_ROOT).returncode == 0
