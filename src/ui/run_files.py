"""The run folder's files the page shows: the design report and the downloads (split out of presenters, which
re-exports both). Only regular files directly in the run folder or its kit / electrical folders, never a symlink."""

import errno
import os
import stat
from pathlib import Path
from typing import Final, NamedTuple, Optional

from src.schemas.electrical_files import ELECTRICAL_DOWNLOADS, ELECTRICAL_SUBDIR
from src.schemas.kit_files import KIT_DOWNLOADS, KIT_SUBDIR, SHEET_GLOB, SHEETS_DIR

DOWNLOAD_SUFFIXES: Final[frozenset[str]] = frozenset({".json", ".step", ".vsp3", ".param", ".md", ".pdf", ".xml",
                                                      ".lua"})
DIR_FLAGS: Final[int] = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
FILE_FLAGS: Final[int] = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
# ENOENT: gone; ELOOP: a symlink met with O_NOFOLLOW; ENOTDIR: a file (or link) where a folder should be.
MISSING_ERRNOS: Final[frozenset[int]] = frozenset({errno.ENOENT, errno.ELOOP, errno.ENOTDIR})


def read_report(out_dir: Optional[Path], report_path: Optional[Path]) -> Optional[str]:
    """design_report.md text if it sits directly in the run folder and is still readable, else None."""
    if out_dir is None or report_path is None:
        return None
    path: Path = report_path.resolve()
    if path.parent != out_dir.resolve() or path.is_symlink():
        return None
    try:
        return path.read_text(encoding="utf-8")
    except OSError:  # run folder deleted while the result is still on screen
        return None


def _is_plain_file_in(path: Path, folder: Path) -> bool:
    return path.is_file() and not path.is_symlink() and path.resolve().parent == folder


def _real_folder(path: Path) -> bool:
    return path.is_dir() and not path.is_symlink()


def _kit_files(kit: Path) -> list[Path]:
    """The build sheet and parts list, then the DXF sheets (regular files only, never through a symlink)."""
    if not _real_folder(kit):
        return []
    files = [p for p in (kit / name for name in KIT_DOWNLOADS) if _is_plain_file_in(p, kit.resolve())]
    sheets = kit / SHEETS_DIR
    if _real_folder(sheets):
        files += sorted(p for p in sheets.glob(SHEET_GLOB) if _is_plain_file_in(p, sheets.resolve()))
    return files


def _electrical_files(folder: Path) -> list[Path]:
    """The connection table from the `electrical` folder (a regular file only, never through a symlink)."""
    if not _real_folder(folder):
        return []
    return [p for p in (folder / name for name in ELECTRICAL_DOWNLOADS) if _is_plain_file_in(p, folder.resolve())]


def downloadable_files(out_dir: Path) -> list[Path]:
    """Regular artifact files directly inside the run folder (no symlinks, no sub-folders), then the connection table
    from its `electrical` folder and the kit's build sheet, parts list and DXF sheets from its `kit` folder."""
    root: Path = out_dir.resolve()
    if not root.is_dir():  # run folder deleted while the result is still on screen
        return []
    files = sorted(p for p in root.iterdir() if p.suffix in DOWNLOAD_SUFFIXES and _is_plain_file_in(p, root))
    return [*files, *_electrical_files(root / ELECTRICAL_SUBDIR), *_kit_files(root / KIT_SUBDIR)]


def resolve_download(out_dir: Path, relative: str) -> Optional[Path]:
    """The listed file whose run-folder-relative POSIX path equals `relative`, else None. A whitelist by equality with
    `downloadable_files`, so `..`, absolute paths, symlinks and unlisted types never resolve."""
    root: Path = out_dir.resolve()
    for path in downloadable_files(out_dir):
        if path.relative_to(root).as_posix() == relative:
            return path
    return None


class RunFile(NamedTuple):
    """An open, regular run file: the caller owns `fd` and must close it."""

    fd: int
    size: int


def _open_or_none(name: str, flags: int, dir_fd: Optional[int]) -> Optional[int]:
    """`os.open`, with "not there / a link / not a folder" as None; any other error propagates (a real fault)."""
    try:
        return os.open(name, flags, dir_fd=dir_fd)
    except OSError as exc:
        if exc.errno in MISSING_ERRNOS:
            return None
        raise


def _open_leaf(root_fd: int, parts: list[str]) -> Optional[int]:
    """Walk `parts[:-1]` from `root_fd` one real folder at a time, then open the leaf; never through a link."""
    dir_fd = root_fd
    try:
        for part in parts[:-1]:
            next_fd = _open_or_none(part, DIR_FLAGS, dir_fd)
            if next_fd is None:
                return None
            if dir_fd != root_fd:
                os.close(dir_fd)
            dir_fd = next_fd
        return _open_or_none(parts[-1], FILE_FLAGS, dir_fd)
    finally:
        if dir_fd != root_fd:
            os.close(dir_fd)


def open_run_file(out_dir: Path, relative: str) -> Optional[RunFile]:
    """Open `relative` (a POSIX path inside the run folder) for reading, so what is served is exactly what was
    checked: every folder is opened with O_NOFOLLOW from its parent's descriptor, the file with O_NOFOLLOW |
    O_NONBLOCK (a FIFO never blocks), and the open file must be a regular file. None when it is missing, is or passes
    through a symlink, or is not a regular file."""
    parts = relative.split("/")
    if any(part in ("", ".", "..") for part in parts):
        return None
    root_fd = _open_or_none(str(out_dir), DIR_FLAGS, None)
    if root_fd is None:
        return None
    try:
        fd = _open_leaf(root_fd, parts)
    finally:
        os.close(root_fd)
    if fd is None:
        return None
    try:
        info = os.fstat(fd)
    except OSError:
        os.close(fd)
        raise
    if not stat.S_ISREG(info.st_mode):
        os.close(fd)
        return None
    return RunFile(fd, info.st_size)
