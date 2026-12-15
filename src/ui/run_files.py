"""The run folder's files the page shows: the design report and the downloads (split out of presenters, which
re-exports both). Only regular files directly in the run folder or its kit / electrical folders, never a symlink."""

from pathlib import Path
from typing import Final, Optional

from src.schemas.electrical_files import ELECTRICAL_DOWNLOADS, ELECTRICAL_SUBDIR
from src.schemas.kit_files import KIT_DOWNLOADS, KIT_SUBDIR, SHEET_GLOB, SHEETS_DIR

DOWNLOAD_SUFFIXES: Final[frozenset[str]] = frozenset({".json", ".step", ".vsp3", ".param", ".md", ".pdf", ".xml",
                                                      ".lua"})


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
