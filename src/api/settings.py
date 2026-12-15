"""API settings, read from the same environment variables the Streamlit app reads."""
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Mapping

from src import pipeline
from src.tools.database.seed_data import DEFAULT_DB_PATH

DEFAULT_ALLOWED_HOSTS: Final[tuple[str, ...]] = ("127.0.0.1", "localhost")
OUTPUTS_ENV: Final[str] = "ISR_FORGE_OUTPUTS"
DB_ENV: Final[str] = "ISR_FORGE_DB"
ALLOWED_HOSTS_ENV: Final[str] = "ISR_FORGE_ALLOWED_HOSTS"


@dataclass(frozen=True)
class ApiSettings:
    outputs_root: Path
    db_path: Path
    allowed_hosts: tuple[str, ...] = DEFAULT_ALLOWED_HOSTS

    @classmethod
    def from_env(cls, env: Mapping[str, str] = os.environ) -> "ApiSettings":
        hosts = tuple(h.strip() for h in env.get(ALLOWED_HOSTS_ENV, "").split(",") if h.strip())
        return cls(outputs_root=Path(env.get(OUTPUTS_ENV, str(pipeline.DEFAULT_OUTPUTS_ROOT))),
                   db_path=Path(env.get(DB_ENV, str(DEFAULT_DB_PATH))),
                   allowed_hosts=hosts or DEFAULT_ALLOWED_HOSTS)
