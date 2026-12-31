"""The geometry kernel's own errors (OpenCascade, through OCP): what a shape it cannot build raises.

A kit whose parts' solids the kernel cannot build is a kit that cannot be checked, not a fault of the code: where the
kit's checks build solids, these become a `KitUnavailable` naming the part (`joint_scene.Scene`). Only these: a
programming error (AttributeError, KeyError, ...) still goes up (rb-faults review I3). The kernel's program, memory and
licence errors are not geometry and are left out."""

from typing import Final

from OCP.Standard import (Standard_ConstructionError, Standard_DimensionError, Standard_DomainError, Standard_Failure,
                          Standard_NoSuchObject, Standard_NullObject, Standard_OutOfRange, Standard_RangeError)
from OCP.StdFail import StdFail_InfiniteSolutions, StdFail_NotDone, StdFail_Undefined

from src.tools.fabrication.tubes import KitUnavailable

KERNEL_ERRORS: Final[tuple[type[Exception], ...]] = (
    Standard_Failure, Standard_ConstructionError, Standard_DimensionError, Standard_DomainError, Standard_NoSuchObject,
    Standard_NullObject, Standard_OutOfRange, Standard_RangeError, StdFail_NotDone, StdFail_InfiniteSolutions,
    StdFail_Undefined)


class KernelRefusal(KitUnavailable):
    """A kit whose geometry the kernel could not build: no pod is known to cure it (`build_kit`)."""

    grows = None
