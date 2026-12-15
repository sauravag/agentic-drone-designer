"""run_summary.json (and the other stage files) are replaced whole: a reader never sees half a file."""
import os
from pathlib import Path

import pytest

from src import pipeline
from src.agent import graph
from src.agent.nodes import _write
from src.fs_atomic import write_text_atomic


def _failing_replace(*_args, **_kwargs):
    raise OSError("disk full")


def test_a_failed_replace_keeps_the_old_file_and_leaves_no_temp(tmp_path, monkeypatch):
    target = tmp_path / "run_summary.json"
    target.write_text("old")
    monkeypatch.setattr(os, "replace", _failing_replace)
    with pytest.raises(OSError):
        write_text_atomic(target, "new")
    assert target.read_text() == "old" and [p.name for p in tmp_path.iterdir()] == ["run_summary.json"]


def test_every_run_summary_writer_goes_through_the_atomic_write(tmp_path, monkeypatch):
    target = tmp_path / "run_summary.json"
    target.write_text("old")
    monkeypatch.setattr(os, "replace", _failing_replace)
    with pytest.raises(OSError):
        pipeline._write_json(target, {"status": "ok"})
    with pytest.raises(OSError):
        _write({"out_dir": str(tmp_path)}, "run_summary.json", {"status": "converged"})
    with pytest.raises(OSError):
        graph._write_failed_summary({"out_dir": str(tmp_path), "run_id": "x"}, RuntimeError("boom"))
    assert target.read_text() == "old"
