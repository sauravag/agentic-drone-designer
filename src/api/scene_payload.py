"""GET /api/runs/{id}/scene's body: the aircraft mesh and the replayed flight as drawable JSON for the page's
built-in three.js view (user decision Q2).

The mesh is `viewer_model.json` (written by the CAD stage) and the replay is the SITL attempt `sitl_report.json`
names, the same two files `viewer.html` is built from. Every read goes through `open_run_file`: no link, no FIFO,
nothing outside the run folder. Every shown number is server text (N3): the CG line, part masses and the readouts'
printf formats and units; the browser only draws. A mesh over `MAX_SCENE_TRIANGLES` is refused, never decimated (N2).
Kept free of Streamlit.
"""
import json
import logging
import math
import os
from pathlib import Path
from typing import Any, Final, Literal, Optional, Sequence, TypeVar

from src.ui.agent_service import AgentRunView
from src.ui.presenters import cad_rows, sizing_summary
from src.ui.run_files import open_run_file
from src.viewer.build import TRACE_KEYS, VIEWER_MODEL_FILE, ViewerError, check_model, load_trace

logger = logging.getLogger(__name__)

SCENE_FORMAT_VERSION: Final[int] = 1
MAX_SCENE_TRIANGLES: Final[int] = 400_000
MAX_REPLAY_SAMPLES: Final[int] = 5_000
NO_SCENE_MESSAGE: Final[str] = "This run has no 3D model."
SCENE_UNREADABLE_MESSAGE: Final[str] = "This run's 3D model cannot be read."
SCENE_TOO_LARGE_TEMPLATE: Final[str] = ("This model has {triangles:,} triangles, more than the {limit:,} the page "
                                        "draws. Download viewer.html or the STEP files from the Files tab.")
REPLAY_THINNED_TEMPLATE: Final[str] = "The replay shows {shown:,} of {recorded:,} recorded samples."
NO_POSE_NOTE: Final[str] = "Heading and position were not recorded for this run."  # viewer.html's wording
SCENE_FRAME: Final[str] = "x_aft_y_right_z_up"  # src/tools/aero_cad/mesh_export.py FRAME
POSE_KEYS: Final = ("heading_deg", "north_m", "east_m")
STATIC_MARGIN_LABEL: Final[str] = "Static margin"
# (key, label, printf format, unit). Heading is "%.1f" (L4): a recorded 359.6 must not read "360°".
READOUTS: Final[tuple[tuple[str, str, str, str], ...]] = (
    ("t_s", "Time", "%.1f", "s"),
    ("agl_m", "Altitude", "%.1f", "m"),
    ("airspeed_ms", "Airspeed", "%.1f", "m/s"),
    ("roll_deg", "Roll", "%.1f", "°"),
    ("pitch_deg", "Pitch", "%.1f", "°"),
    ("heading_deg", "Heading", "%.1f", "°"),
)
POSE_READOUT_KEY: Final[str] = "heading_deg"  # listed only when the trace has pose
BYTES_PER_TRIANGLE: Final[int] = 12  # three uint32 indices
BASE64_QUANTUM: Final[int] = 4  # every 4 base64 characters carry 3 bytes
MIN_THIN_LIMIT: Final[int] = 2  # the first and the last sample
# What reading a run's JSON can raise: ViewerError (unreadable or malformed), ValueError (not JSON, or an integer past
# Python's digit limit) and RecursionError (arrays nested too deep). Any of them only means "this file cannot be read".
UNREADABLE: Final[tuple[type[Exception], ...]] = (ViewerError, ValueError, RecursionError)

T = TypeVar("T")
SceneErrorCode = Literal["not_found", "too_large"]


class SceneUnavailable(Exception):
    """The run has no drawable scene: `code` is the API error code and `message` the sentence shown."""

    def __init__(self, code: SceneErrorCode, message: str) -> None:
        super().__init__(message)
        self.code: SceneErrorCode = code
        self.message: str = message


def triangle_count(indices_b64: str) -> int:
    """Triangles in a base64 uint32 index array, from its length alone (decoded bytes / 12), without decoding."""
    padding: int = len(indices_b64) - len(indices_b64.rstrip("="))
    decoded_bytes: int = len(indices_b64) * 3 // BASE64_QUANTUM - padding
    return max(decoded_bytes, 0) // BYTES_PER_TRIANGLE


def thin_samples(samples: Sequence[T], limit: int) -> list[T]:
    """At most `limit` samples: unchanged when there are no more than that, else exactly `limit` at indices
    round(i * (n - 1) / (limit - 1)), so the first and the last are always kept (L3)."""
    if limit < MIN_THIN_LIMIT:
        raise ValueError(f"limit must be at least {MIN_THIN_LIMIT}, got {limit}")
    count: int = len(samples)
    if count <= limit:
        return list(samples)
    return [samples[round(i * (count - 1) / (limit - 1))] for i in range(limit)]


def scene_description(view: AgentRunView, part_count: int) -> str:
    """One sentence for the view's text alternative, from the sizing presenter."""
    parts_text: str = f"{part_count} parts shown."
    if view.sizing is None:
        return parts_text
    rows: dict[str, str] = dict(sizing_summary(view.sizing))
    return f"{rows['Layout']}, wingspan {rows['Wingspan']}, fuselage {rows['Fuselage (L × D)']}; {parts_text}"


def _chips(view: AgentRunView) -> list[dict[str, str]]:
    if view.cad is None:
        return []
    return [{"label": label, "value": value} for label, value in cad_rows(view.cad, view.fabrication)
            if label == STATIC_MARGIN_LABEL]


def _run_text(run_dir: Path, relative: str) -> Optional[str]:
    """The run file's UTF-8 text through `open_run_file` (None when it is missing, is or passes through a link, or
    is not a regular file). A file that is there but cannot be read raises ViewerError."""
    try:
        opened = open_run_file(run_dir, relative)
        if opened is None:
            return None
        with os.fdopen(opened.fd, "rb") as handle:
            return handle.read().decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ViewerError(f"cannot read {relative}: {exc}") from exc


def _read_model(run_dir: Path) -> dict[str, Any]:
    text: Optional[str] = None
    try:
        text = _run_text(run_dir, VIEWER_MODEL_FILE)
        if text is not None:
            return check_model(json.loads(text), run_dir / VIEWER_MODEL_FILE)
    except UNREADABLE:
        logger.warning("run %s: the 3D model cannot be read", run_dir.name, exc_info=True)
        raise SceneUnavailable("not_found", SCENE_UNREADABLE_MESSAGE) from None
    raise SceneUnavailable("not_found", NO_SCENE_MESSAGE)


def _part(part: dict[str, Any]) -> dict[str, Any]:
    mass: Any = part.get("mass_kg")
    return {"name": part["name"], "group": part["group"],
            "mass_text": None if mass is None else f"{mass:.2f} kg",
            "positions_b64": part["positions_b64"], "indices_b64": part["indices_b64"],
            "triangles": triangle_count(part["indices_b64"])}


def _cg_text(model: dict[str, Any]) -> str:
    x, y, z = (f"{value:.3f}" for value in model["cg_m"])
    return f"CG x {x} (aft of nose), y {y}, z {z} m · {model['mass_kg']:.2f} kg"


def _is_finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _has_pose(trace: Sequence[dict[str, Any]]) -> bool:
    return all(_is_finite_number(sample.get(key)) for sample in trace for key in POSE_KEYS)


def _replay(trace: list[dict[str, Any]], sitl_passed: Optional[bool]) -> dict[str, Any]:
    has_pose: bool = _has_pose(trace)
    keys: tuple[str, ...] = (*TRACE_KEYS, *POSE_KEYS) if has_pose else TRACE_KEYS
    samples: list[dict[str, Any]] = thin_samples([{key: sample[key] for key in keys} for sample in trace],
                                                 MAX_REPLAY_SAMPLES)
    notes: list[str] = [] if has_pose else [NO_POSE_NOTE]
    if len(samples) < len(trace):
        notes.append(REPLAY_THINNED_TEMPLATE.format(shown=len(samples), recorded=len(trace)))
    readouts = [{"key": key, "label": label, "format": fmt, "unit": unit} for key, label, fmt, unit in READOUTS
                if has_pose or key != POSE_READOUT_KEY]
    return {"samples": samples, "has_pose": has_pose, "sitl_passed": sitl_passed, "readouts": readouts,
            "notes": notes}


def _replay_or_none(run_dir: Path) -> Optional[dict[str, Any]]:
    """The replay, or None when there is none or it cannot be read (logged; the model is still shown)."""
    try:
        trace, sitl_passed = load_trace(run_dir, read_text=lambda relative: _run_text(run_dir, relative))
    except UNREADABLE:
        logger.warning("run %s: the flight replay cannot be read", run_dir.name, exc_info=True)
        return None
    return None if trace is None else _replay(trace, sitl_passed)


def scene_payload(run_dir: Path, view: AgentRunView) -> dict[str, Any]:
    """The scene JSON for a finished run. Raises SceneUnavailable: `not_found` when there is no model (or it is a
    link) or it cannot be read, `too_large` when its triangles exceed MAX_SCENE_TRIANGLES."""
    model: dict[str, Any] = _read_model(run_dir)
    parts: list[dict[str, Any]] = [_part(part) for part in model["parts"]]
    triangles: int = sum(part["triangles"] for part in parts)
    if triangles > MAX_SCENE_TRIANGLES:
        raise SceneUnavailable("too_large", SCENE_TOO_LARGE_TEMPLATE.format(triangles=triangles,
                                                                            limit=MAX_SCENE_TRIANGLES))
    return {"format_version": SCENE_FORMAT_VERSION, "frame": SCENE_FRAME, "cg_m": list(model["cg_m"]),
            "cg_text": _cg_text(model), "description": scene_description(view, len(parts)),
            "chips": _chips(view), "triangles": triangles, "parts": parts, "replay": _replay_or_none(run_dir)}
