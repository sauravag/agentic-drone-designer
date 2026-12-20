"""The web scene guard mirrors the server's triangle cap and no-replay wording, so the two cannot drift apart silently."""
import re
from pathlib import Path
from typing import Final

from src.api.scene_payload import MAX_SCENE_TRIANGLES, REPLAY_UNREADABLE_NOTE

SCENE_GUARDS_TS: Final[Path] = (Path(__file__).resolve().parent.parent / "web" / "src" / "viewer3d"
                                / "sceneGuards.ts")


def _source() -> str:
    return SCENE_GUARDS_TS.read_text(encoding="utf-8")


def test_web_scene_triangle_cap_matches_the_server():
    match = re.search(r"export const MAX_SCENE_TRIANGLES = ([\d_]+);", _source())
    assert match, "sceneGuards.ts must declare MAX_SCENE_TRIANGLES"
    assert int(match.group(1).replace("_", "")) == MAX_SCENE_TRIANGLES, (
        "update MAX_SCENE_TRIANGLES to match src/api/scene_payload.py")


def test_web_replay_unreadable_note_matches_the_server():
    match = re.search(r'export const REPLAY_UNREADABLE_NOTE = "([^"]+)";', _source())
    assert match, "sceneGuards.ts must declare REPLAY_UNREADABLE_NOTE as a string literal"
    assert match.group(1) == REPLAY_UNREADABLE_NOTE, (
        "update REPLAY_UNREADABLE_NOTE to match src/api/scene_payload.py")
