"""run_summary.json (and the other stage files) are replaced whole: a reader never sees half a file."""
import os
import tempfile
from pathlib import Path

import pytest

from src import pipeline
from src.agent import graph
from src.agent.nodes import _write
from src.fs_atomic import FILE_MODE, write_text_atomic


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


def test_each_write_uses_its_own_temp_file_in_the_target_folder(tmp_path, monkeypatch):
    target = tmp_path / "run_summary.json"
    sources: list[Path] = []
    real_replace = os.replace

    def recording_replace(src, dst):
        sources.append(Path(src))
        real_replace(src, dst)

    monkeypatch.setattr(os, "replace", recording_replace)
    write_text_atomic(target, "one")
    write_text_atomic(target, "two")
    assert target.read_text() == "two" and len(set(sources)) == 2
    assert (target.stat().st_mode & 0o777) == FILE_MODE  # readable like a plain write_text file, not 0600
    assert all(p.parent == tmp_path and p.name.startswith(".run_summary.json.") and p.suffix == ".tmp"
               for p in sources)


def test_a_failed_write_leaves_another_writers_temp_file_alone(tmp_path, monkeypatch):
    target = tmp_path / "run_summary.json"
    other = tmp_path / ".run_summary.json.tmp"  # the fixed name an earlier version used for every writer
    other.write_text("another writer's half file")
    monkeypatch.setattr(os, "replace", _failing_replace)
    with pytest.raises(OSError):
        write_text_atomic(target, "new")
    assert other.read_text() == "another writer's half file"
    assert sorted(p.name for p in tmp_path.iterdir()) == [".run_summary.json.tmp"]


def _umask() -> int:
    mask = os.umask(0)
    os.umask(mask)
    return mask


def test_the_file_mode_honours_the_umask_read_at_import():
    assert FILE_MODE == 0o666 & ~_umask()


def test_a_failed_fdopen_closes_the_descriptor_and_removes_the_temp(tmp_path, monkeypatch):
    target = tmp_path / "run_summary.json"
    opened: list[int] = []
    real_mkstemp = tempfile.mkstemp

    def recording_mkstemp(*args, **kwargs):
        fd, name = real_mkstemp(*args, **kwargs)
        opened.append(fd)
        return fd, name

    def failing_fdopen(*_args, **_kwargs):
        raise OSError("no file objects left")

    monkeypatch.setattr(tempfile, "mkstemp", recording_mkstemp)
    monkeypatch.setattr(os, "fdopen", failing_fdopen)
    with pytest.raises(OSError):
        write_text_atomic(target, "new")
    with pytest.raises(OSError):
        os.fstat(opened[0])  # closed
    assert list(tmp_path.iterdir()) == []
