"""Where a run's electrical files live, shared by the CAD export (`cad_packer`) and the UI downloads (`presenters`,
which must run on a sizing-only host). No dependencies beyond the standard library: must not import from `src.tools`.

Layout under a run folder: `electrical/connections.csv` (the connection table, ruling A3).
"""

from typing import Final

ELECTRICAL_SUBDIR: Final[str] = "electrical"
CONNECTIONS_FILE: Final[str] = "connections.csv"
ELECTRICAL_DOWNLOADS: Final[tuple[str, ...]] = (CONNECTIONS_FILE,)
