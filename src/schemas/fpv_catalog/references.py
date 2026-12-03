"""Commercial frames and builds and published practice defaults (Task 5); every row and gap is recorded in
`docs/research/2026-12-03-fpv-references.md`."""

from typing import Final

from src.schemas.fpv_references import CommercialBuild, CommercialFrame, PracticeDefault

COMMERCIAL_FRAMES: Final[tuple[CommercialFrame, ...]] = ()
COMMERCIAL_BUILDS: Final[tuple[CommercialBuild, ...]] = ()
PRACTICE_DEFAULTS: Final[tuple[PracticeDefault, ...]] = ()
# Declared gaps: prop sizes with no sourced frame / freestyle build, and (profile, field) keys with no sourced default.
SIZES_WITHOUT_FRAME: Final[frozenset[int]] = frozenset()
SIZES_WITHOUT_FREESTYLE_BUILDS: Final[frozenset[int]] = frozenset()
MISSING_PRACTICE_DEFAULTS: Final[frozenset[tuple[str, str]]] = frozenset()
