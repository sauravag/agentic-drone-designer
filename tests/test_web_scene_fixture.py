"""The hand-written web scene fixture keeps the server's scene shape: the same keys at every level."""
import json
from pathlib import Path
from typing import Any, Final

from tests.api_helpers import TWO_PARTS, planted_scene_run, scene_trace

SCENE_FIXTURE: Final[Path] = Path(__file__).resolve().parents[1] / "web" / "src" / "test" / "fixtures" / "scene.json"
FIXTURE_SAMPLES: Final[int] = 20


def _key_sets(scene: dict[str, Any]) -> dict[str, set[str]]:
    replay: dict[str, Any] = scene["replay"]
    return {"top level": set(scene), "part": set(scene["parts"][0]), "replay": set(replay),
            "sample": set(replay["samples"][0]), "readout": set(replay["readouts"][0])}


def test_the_scene_fixture_has_the_servers_keys(quick_run):
    client, run_id, _ = planted_scene_run(quick_run, parts=TWO_PARTS, trace=scene_trace(FIXTURE_SAMPLES, pose=True))
    response = client.get(f"/api/runs/{run_id}/scene")
    assert response.status_code == 200, response.text
    fixture: dict[str, Any] = json.loads(SCENE_FIXTURE.read_text(encoding="utf-8"))
    assert _key_sets(fixture) == _key_sets(response.json())
    assert [readout["key"] for readout in fixture["replay"]["readouts"]] == [
        readout["key"] for readout in response.json()["replay"]["readouts"]]
