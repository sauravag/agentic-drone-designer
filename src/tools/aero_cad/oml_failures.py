"""What a run says when OpenVSP gave no solid model at some wing stations: a modelling failure the balance search had to
step over, so the station it chose, and any re-sizing that followed, may owe more to the failure than to the design."""

from typing import Final, Sequence

NO_SOLID_TEXT: Final[str] = "OpenVSP gave no solid model at wing station(s)"


def stations_without_oml_text(stations: Sequence[float]) -> str:
    """The unjudged stations and what that means for the result; empty when every station was judged."""
    if not stations:
        return ""
    listed: str = ", ".join(f"{s:.3f}" for s in stations)
    return (f"{NO_SOLID_TEXT} {listed}, so the balance search could not judge them: the static margin and the "
            f"re-sizing it drives may come from this modelling failure, not from the design")
