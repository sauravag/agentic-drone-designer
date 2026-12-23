"""Why an aircraft cannot be packed: raised by the OML loader (`oml`) and the packer (`cad_packer`), booked by the
balance search (`build`)."""


class CADPackingError(RuntimeError):
    """The aircraft cannot be packaged (e.g. no airframe mass left, or no collision-free slot)."""


class PackingSlotError(CADPackingError):
    """No collision-free, skin-contained fuselage slot for the battery or avionics bay."""


class OmlNotWatertightError(CADPackingError):
    """OpenVSP's trimmed STEP does not hold the aircraft at this layout: no solid at all (its "STEP cutout lies in no
    face" trim failure), or solids without the pod, the wing, a tail panel or a whole boom, with invalid faces, or
    short of skin. The wing station decides it, so the balance search books the station infeasible (Task 18)."""
