"""Why a kit cannot be built, and which side of the pod would have to grow for it (`tubes` and `kit` re-export it)."""

from typing import Literal, Optional, Union

PodSide = Literal["width", "height", "length"]


class _Unsaid:
    """`grows` not given: the class's own side stays (an explicit None is kept as None)."""


UNSAID = _Unsaid()


class KitUnavailable(Exception):
    """The airframe cannot be built from stock; the message is user-facing. `grows` names the side of the pod that has
    to grow for it to build, the width unless said otherwise (`kit_pod`; a round pod has one diameter); a subclass may
    set None: the pod is not what has to change. `needed_m`: the size that side needs, when the check knows it."""

    grows: Optional[PodSide] = "width"
    needed_m: Optional[float] = None

    def __init__(self, *args: object, grows: Union[Optional[PodSide], _Unsaid] = UNSAID,
                 needed_m: Optional[float] = None) -> None:
        super().__init__(*args)
        if not isinstance(grows, _Unsaid):  # an explicit None says no side of the pod cures it
            self.grows = grows
        if needed_m is not None:
            self.needed_m = needed_m


def rollup_state(refusal: KitUnavailable) -> Optional[dict[str, tuple]]:
    """The state `all_refused` adds to a refusal (each other root's cause, `root_causes`), for the custom
    `__reduce__` of a refusal with keyword-only attributes: pickle and copy restore it (Task 6g ruling); None
    without."""
    causes = getattr(refusal, "root_causes", None)
    return None if causes is None else {"root_causes": causes}
