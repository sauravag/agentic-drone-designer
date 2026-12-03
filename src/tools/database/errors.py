"""Catalogue lookup errors: a leaf module (no imports), so the FPV seeder can raise them without loading the matcher."""


class ComponentNotFoundError(LookupError):
    """No catalog part satisfies the requirement."""
