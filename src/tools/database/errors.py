"""Catalogue lookup errors: a leaf module (no imports), so the FPV seeder can raise them without loading the matcher."""


class ComponentNotFoundError(LookupError):
    """No catalog part satisfies the requirement."""


class GensetBookingMismatchError(ValueError):
    """The BOM's genset is not the one sizing booked (ruling L-17): the run's catalogue is not the one sizing used."""
