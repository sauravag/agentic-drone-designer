"""Capture sizing's drag build-up while the app runs, and split one captured CD0 into its terms (research only).

`capture()` wraps `mission_solver.parasite_drag_coefficient` (the one place sizing builds CD0, called once per
aerodynamic evaluation in `_aero_state`) and `mission_solver.induced_drag_factor`, and records every call. Nothing in
the app changes: the wrappers return what the originals return. `split()` recomputes each term with the app's own
functions from one recorded call, so the terms add up to the app's CD0 (checked).
"""

import math
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from src.tools.sizing import aero_model as am
from src.tools.sizing import mission_solver as ms

SPLIT_TOL: float = 1e-12
KEY_DIGITS: int = 12  # significant digits of the geometry key used to count distinct evaluations


@dataclass
class DragLog:
    calls: list[dict[str, Any]] = field(default_factory=list)
    k_calls: int = 0

    def distinct(self) -> int:
        return len({c["key"] for c in self.calls})


def _round(value: float) -> str:
    return f"{value:.{KEY_DIGITS}g}"


def _key(args: tuple, kwargs: dict) -> str:
    """A hashable summary of one call's geometry and flow inputs (what a memoised in-loop check would key on)."""
    wing, tail, profile, pod, reynolds, booms, rotors, rotor_d = args[:8]
    parts = [wing, tail, profile, pod.width_m, pod.height_m, pod.length_m, pod.corner_radius_m, pod.nose_length_m,
             reynolds, rotors, rotor_d, *[x for b in booms for x in (b.count, b.length_m, b.diameter_m)],
             *[kwargs.get(k, 0.0) for k in ("wing_profile_delta", "camera_open_m2", "gear_drag_m2")]]
    return "|".join(_round(float(p)) for p in parts)


def capture() -> tuple[DragLog, Callable[[], None]]:
    """Install the recording wrappers; returns the log and a function that removes them."""
    log = DragLog()
    original_cd0, original_k = ms.parasite_drag_coefficient, ms.induced_drag_factor

    def cd0_wrapper(*args: Any, **kwargs: Any) -> float:
        result: float = original_cd0(*args, **kwargs)
        log.calls.append({"args": args, "kwargs": kwargs, "result": result, "key": _key(args, kwargs)})
        return result

    def k_wrapper(aspect_ratio: float) -> float:
        log.k_calls += 1
        return original_k(aspect_ratio)

    ms.parasite_drag_coefficient, ms.induced_drag_factor = cd0_wrapper, k_wrapper

    def restore() -> None:
        ms.parasite_drag_coefficient, ms.induced_drag_factor = original_cd0, original_k

    return log, restore


def matching_call(log: DragLog, cd0: float, wing_area_m2: float, correction_m2: float) -> Optional[dict[str, Any]]:
    """The last recorded call whose CD0 (plus the knob's drag-area correction) is the record's CD0 at its wing area."""
    for call in reversed(log.calls):
        if call["args"][0] == wing_area_m2 and math.isclose(call["result"] + correction_m2 / wing_area_m2, cd0,
                                                            rel_tol=1e-12, abs_tol=1e-15):
            return call
    return None


def split(call: dict[str, Any], cd0_record: float) -> dict[str, float]:
    """Each term of sizing's CD0 (referenced to the wing area) from one recorded `parasite_drag_coefficient` call."""
    wing, tail, profile, pod, reynolds, booms, rotors, rotor_d = call["args"][:8]
    kw = call["kwargs"]
    delta = kw.get("wing_profile_delta", 0.0)
    per_m = reynolds / pod.length_m
    terms: dict[str, float] = {
        "wing_profile": profile + delta, "tail_profile": profile * tail / wing,
        "pod_friction": am.fuselage_drag_ratio(pod, reynolds, wing) - am.nose_drag_area_m2(pod) / wing,
        "pod_blunt_nose": am.nose_drag_area_m2(pod) / wing,
        **{f"boom_{b.name}": am.boom_drag_area_ratio(b, per_m, wing) for b in booms},
        "stopped_rotors": rotors * am.STOPPED_ROTOR_DRAG_COEFF * rotor_d**2 / wing,
    }
    clean: float = sum(terms.values())
    terms["misc_factor_share"] = (am.MISC_DRAG_FACTOR - 1.0) * clean
    camera = kw.get("camera_open_m2", 0.0)
    terms["camera"] = am.camera_drag_area_m2(camera, clean * wing) / wing if camera > 0.0 else 0.0
    terms["gear"] = kw.get("gear_drag_m2", 0.0) / wing
    terms["cd0_correction_knob"] = cd0_record - call["result"]
    total = sum(terms.values())
    if not math.isclose(total, cd0_record, rel_tol=1e-9, abs_tol=SPLIT_TOL):
        raise ValueError(f"the drag terms add up to {total:.8f}, not the record's {cd0_record:.8f}")
    return terms


def inputs_of(call: dict[str, Any]) -> dict[str, Any]:
    """The recorded call's inputs, JSON-ready (the pod and booms as plain numbers)."""
    wing, tail, profile, pod, reynolds, booms, rotors, rotor_d = call["args"][:8]
    return {"wing_area_m2": wing, "tail_area_m2": tail, "profile_cd": profile, "pod_reynolds": reynolds,
            "pod": {"width_m": pod.width_m, "height_m": pod.height_m, "length_m": pod.length_m,
                    "corner_radius_m": pod.corner_radius_m, "nose_length_m": pod.nose_length_m,
                    "is_round": pod.is_round, "wetted_area_m2": pod.wetted_area_m2,
                    "equivalent_diameter_m": pod.equivalent_diameter_m,
                    "form_factor": am.body_form_factor(pod.length_m / pod.equivalent_diameter_m),
                    "corner_factor": am.corner_drag_factor(pod), "cf": am.turbulent_skin_friction(reynolds)},
            "booms": [{"name": b.name, "count": b.count, "length_m": b.length_m, "diameter_m": b.diameter_m}
                      for b in booms],
            "rotor_count": rotors, "rotor_diameter_m": rotor_d, **dict(call["kwargs"])}
