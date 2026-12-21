"""Shared helpers for the API tests: settings that point at a temp folder and a client that runs the lifespan."""
import base64
import itertools
import json
import shutil
import struct
from pathlib import Path
from typing import Any, Final, Iterable, Iterator, Optional, Sequence

from fastapi.testclient import TestClient

from src.api.app import DesignRunner, create_app
from src.api.settings import ApiSettings

TEST_HOSTS: Final[tuple[str, ...]] = ("testserver",)


def api_settings(tmp_path: Path, db_path: Path) -> ApiSettings:
    return ApiSettings(outputs_root=tmp_path / "outputs", db_path=db_path, allowed_hosts=TEST_HOSTS)


def api_client(settings: ApiSettings, runner: Optional[DesignRunner] = None) -> TestClient:
    """Always use as a context manager (`with api_client(...) as client`) so the lifespan runs."""
    return TestClient(create_app(settings, runner))


def parse_sse(lines: Iterable[str]) -> Iterator[tuple[str, dict[str, Any]]]:
    """(event, json data) pairs from SSE lines as they arrive; heartbeat comments are skipped."""
    kind: Optional[str] = None
    for line in lines:
        if line.startswith("event: "):
            kind = line[len("event: "):]
        elif line.startswith("data: ") and kind is not None:
            yield kind, json.loads(line[len("data: "):])
            kind = None


def job_events(client: TestClient, job_id: str) -> list[tuple[str, dict[str, Any]]]:
    """Read a job's SSE stream until the server closes it (it always does after the terminal event)."""
    with client.stream("GET", f"/api/jobs/{job_id}/events") as response:
        assert response.status_code == 200
        return list(parse_sse(response.iter_lines()))


def copy_run(run_dir: Path, run_id: str) -> Path:
    """Copy a finished run's folder beside it under a new id (so a test can damage it)."""
    copy = run_dir.parent / run_id
    shutil.copytree(run_dir, copy)
    return copy


def edit_summary(folder: Path, **changes: object) -> None:
    """Rewrite a run folder's run_summary.json with `changes` applied."""
    summary = json.loads((folder / "run_summary.json").read_text())
    (folder / "run_summary.json").write_text(json.dumps({**summary, **changes}))


# The scene endpoint's planted run (Task 5; Task 10's drift test reuses it): a quick run's copy with a tiny
# viewer_model.json and, optionally, a replayed SITL attempt.
_planted_ids = itertools.count(1)


def _b64(fmt: str, values: Sequence[float]) -> str:
    return base64.b64encode(struct.pack(f"<{len(values)}{fmt}", *values)).decode("ascii")


def scene_part(name: str, group: str, triangles: int, mass_kg: Optional[float] = None) -> dict[str, Any]:
    """One viewer_model.json part: `triangles` triangles over 3 distinct vertices each (float32 xyz, uint32 index)."""
    positions = [float(i % 7) / 10.0 for i in range(triangles * 9)]
    return {"name": name, "group": group, "mass_kg": mass_kg, "positions_b64": _b64("f", positions),
            "indices_b64": _b64("I", list(range(triangles * 3)))}


TWO_PARTS: Final[tuple[dict[str, Any], ...]] = (scene_part("Wing skin", "skin", 2),
                                                scene_part("Battery", "component", 1, mass_kg=0.12))
SCENE_CG_M: Final[tuple[float, float, float]] = (0.3861, -0.0012, -0.0071)
SCENE_MASS_KG: Final[float] = 4.871


def scene_trace(samples: int, pose: bool) -> list[dict[str, float]]:
    """A truth trace sampled every 0.1 s (t_s 0.0 ... (samples-1)/10), with heading/north/east when `pose`."""
    trace = []
    for i in range(samples):
        sample = {"t_s": round(i * 0.1, 1), "agl_m": 10.0 + i, "roll_deg": 1.5, "pitch_deg": -2.25,
                  "airspeed_ms": 15.0, "extra_key": 1.0}
        if pose:
            sample |= {"heading_deg": 359.6, "north_m": float(i), "east_m": -float(i)}
        trace.append(sample)
    return trace


def write_scene_model(folder: Path, parts: Sequence[dict[str, Any]]) -> None:
    model = {"frame": "x_aft_y_right_z_up", "cg_m": list(SCENE_CG_M), "mass_kg": SCENE_MASS_KG, "parts": list(parts)}
    (folder / "viewer_model.json").write_text(json.dumps(model))


def write_scene_trace(folder: Path, trace: Any, passed: Optional[bool] = True, attempt: Any = 1) -> None:
    """sitl_report.json naming `attempt` as the replayed one, and that attempt's truth trace (any JSON value)."""
    (folder / "sitl_report.json").write_text(json.dumps({"passed": passed, "replay_attempt": attempt}))
    attempt_dir = folder / "sitl" / "attempt_1"
    attempt_dir.mkdir(parents=True, exist_ok=True)
    text = trace if isinstance(trace, str) else json.dumps(trace)
    (attempt_dir / "jsbsim_truth.json").write_text(text)


def planted_scene_run(quick_run: tuple[Any, str, Path], parts: Optional[Sequence[dict[str, Any]]] = TWO_PARTS,
                      trace: Any = None) -> tuple[Any, str, Path]:
    """A fresh copy of the quick run with `parts` as its viewer model (none when None) and, when `trace` is given, a
    SITL report replaying attempt 1 with that trace. Returns (client, run_id, run_dir)."""
    client, run_id, run_dir = quick_run
    copy_id = f"{run_id}-scene{next(_planted_ids)}"
    folder = copy_run(run_dir, copy_id)
    if parts is not None:
        write_scene_model(folder, parts)
    if trace is not None:
        write_scene_trace(folder, trace)
    return client, copy_id, folder
