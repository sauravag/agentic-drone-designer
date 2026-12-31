"""One AVL session by keystrokes, and the parser of what it writes (standard library only).

Driving AVL by keystrokes is fragile across versions, so the session pins and checks what it depends on and fails
loudly (`AvlRunError`) on anything unexpected:
* the version: the banner must say AVL_VERSION (the Docker image builds that version from a checksummed tarball);
* plotting off ("plop", "g"): the image's AVL has a null plot library;
* the mass file applied to every run case ("mset", "0");
* trailing-leg forces ON, set explicitly in OPER's options and read back from AVL's own option listing (3.51 changed
  the default to off, which moves AVL's own sample's spiral root by 80 %; with them on the 3.52 build reproduces the
  sample's stored modes within 1-2 %, the study);
* each point's velocity, density and gravity set in the parameter menu ("m"), then alpha to the CL, and the three
  controls to zero roll, pitch and yaw moment;
* every point's stability-derivative file ("st") must exist, name the expected controls and show the trim reached
  (CL within CL_TOL of the target, roll, pitch and yaw moments within MOMENT_TOL of zero).
Keystrokes adapted from the AVL study's runner (`scripts/research/avl/avl_run.py`, research/avl-check, 75c8e2b2).
"""

import math
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Optional, Sequence

AVL_VERSION: Final[str] = "3.52"
AVL_ENV: Final[str] = "ISR_FORGE_AVL"  # a path to another AVL binary (development); else `avl` on PATH
TIMEOUT_S: Final[float] = 120.0
CL_TOL: Final[float] = 1e-3
MOMENT_TOL: Final[float] = 1e-4
NUMBER: Final[str] = r"-?\d+\.?\d*(?:[eE][-+]?\d+)?"
PAIR: Final[re.Pattern[str]] = re.compile(rf"([A-Za-z][\w']*)\s*=\s*({NUMBER})")
VERSION_LINE: Final[re.Pattern[str]] = re.compile(r"Athena Vortex Lattice\s+Program\s+Version\s+(\S+)")
TRAILING_LEGS: Final[re.Pattern[str]] = re.compile(r"T rail\.leg forces\s*:\s*([TF])")
CONTROL_LINE: Final[re.Pattern[str]] = re.compile(r"^\s*([A-Za-z_]\w*)\s*=\s*(" + NUMBER + r")\s*$", re.MULTILINE)
APPARENT_HEAD: Final[str] = "Apparent mass, inertia"
APPARENT_ROWS: Final[int] = 12
UNRECOGNISED: Final[tuple[str, ...]] = ("not recognized", "Unrecognized", "unrecognized")


class AvlRunError(RuntimeError):
    """AVL could not be run, printed something unexpected, or left an output missing or untrimmed."""


@dataclass(frozen=True)
class TrimRequest:
    name: str
    speed_ms: float
    cl: float


@dataclass(frozen=True)
class SessionOutput:
    stdout: str
    st_files: dict[str, str]  # point name -> the text of its ST file


def avl_command() -> Optional[str]:
    """The AVL binary: $ISR_FORGE_AVL when set, else `avl` on PATH (the Docker image), else None."""
    override = os.environ.get(AVL_ENV)
    if override:
        return override
    return shutil.which("avl")


def st_file_name(point: str) -> str:
    return f"st_{point}.txt"


def keystrokes(requests: Sequence[TrimRequest], rho_kgm3: float, g_ms2: float) -> str:
    keys = ["plop", "g", "", "mset", "0", "oper", "o", "t", ""]
    for r in requests:
        keys += ["m", f"v {r.speed_ms:.6f}", f"d {rho_kgm3:.6f}", f"g {g_ms2:.6f}", "",
                 f"a c {r.cl:.6f}", "d1 rm 0", "d2 pm 0", "d3 ym 0", "x", "st", st_file_name(r.name)]
    return "\n".join(keys + ["", "quit"]) + "\n"


def parse_pairs(text: str) -> dict[str, float]:
    """Every `name = value` in an AVL listing (the first occurrence of a name wins)."""
    found: dict[str, float] = {}
    for key, value in PAIR.findall(text):
        found.setdefault(key, float(value))
    return found


def parse_control_values(st_text: str) -> dict[str, float]:
    """The trimmed deflections an ST file lists, one `name = value` line each, between the totals and the
    derivatives (degrees)."""
    block = st_text[st_text.find("CYff"):st_text.find("Stability-axis derivatives")]
    return {name: float(value) for name, value in CONTROL_LINE.findall(block)}


def parse_apparent(stdout: str) -> dict[str, float]:
    """AVL's apparent (air) mass and inertia as it lists them after reading the mass file (geometry axes; AVL lists
    the tensor, -sum m x z off the diagonal, so Ixz = -that)."""
    start = stdout.find(APPARENT_HEAD)
    if start < 0:
        raise AvlRunError("AVL printed no apparent mass (was the mass file read?)")
    rows = [[float(v) for v in re.findall(NUMBER, line.split("|")[1])]
            for line in stdout[start:].splitlines()[1:APPARENT_ROWS] if line.count("|") == 2]
    try:
        (mxx, _, _), (myy, _), (mzz,), (ixx, _, ixz), (iyy, _), (izz,) = rows
    except ValueError as exc:
        raise AvlRunError(f"AVL's apparent-mass listing has an unexpected form: {rows}") from exc
    return {"mxx": mxx, "myy": myy, "mzz": mzz, "ixx": ixx, "iyy": iyy, "izz": izz, "ixz": -ixz}


def check_stdout(stdout: str) -> None:
    """The version, the trailing-leg forces as set, and no unrecognised command."""
    version = VERSION_LINE.search(stdout)
    if version is None or version.group(1) != AVL_VERSION:
        found = version.group(1) if version else "no banner"
        raise AvlRunError(f"AVL {AVL_VERSION} is pinned; the binary printed {found!r}")
    legs = TRAILING_LEGS.findall(stdout)
    if not legs or legs[-1] != "T":
        raise AvlRunError(f"AVL's trailing-leg forces are not on after setting them (listing shows {legs})")
    bad = [line for line in stdout.splitlines() if any(word in line for word in UNRECOGNISED)]
    if bad:
        raise AvlRunError(f"AVL did not recognise a keystroke: {bad[:3]}")


def check_trim(name: str, st: dict[str, float], target_cl: float, controls: Sequence[str],
               st_text: str) -> None:
    missing = [c for c in controls if c not in parse_control_values(st_text)]
    if missing:
        raise AvlRunError(f"AVL's {name} ST file does not list the controls {missing}")
    for key in ("Alpha", "CLtot", "Cltot", "Cmtot", "Cntot", "CLa", "Clp", "Cnr", "Xnp"):
        if key not in st:
            raise AvlRunError(f"AVL's {name} ST file has no {key}")
    if abs(st["CLtot"] - target_cl) > CL_TOL:
        raise AvlRunError(f"AVL did not trim {name}: CL {st['CLtot']:.4f} against {target_cl:.4f}")
    off = {k: st[k] for k in ("Cltot", "Cmtot", "Cntot") if abs(st[k]) > MOMENT_TOL}
    if off or not all(math.isfinite(v) for v in st.values()):
        raise AvlRunError(f"AVL did not trim {name}: moments left {off}")


def run_session(binary: str, work_dir: Path, model_name: str, requests: Sequence[TrimRequest], rho_kgm3: float,
                g_ms2: float, controls: Sequence[str]) -> SessionOutput:
    """Run AVL on `<work_dir>/<model_name>.avl` (+ .mass) for every request; raises AvlRunError on any surprise."""
    for r in requests:
        (work_dir / st_file_name(r.name)).unlink(missing_ok=True)  # AVL would ask before overwriting
    try:
        proc = subprocess.run([binary, model_name], input=keystrokes(requests, rho_kgm3, g_ms2), cwd=work_dir,
                              text=True, capture_output=True, timeout=TIMEOUT_S, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise AvlRunError(f"AVL could not be run ({binary}): {exc}") from exc
    (work_dir / "avl_stdout.txt").write_text(proc.stdout)
    check_stdout(proc.stdout)
    texts: dict[str, str] = {}
    for r in requests:
        path = work_dir / st_file_name(r.name)
        if not path.is_file():
            raise AvlRunError(f"AVL wrote no {path.name}; its output ends:\n{proc.stdout[-1500:]}")
        texts[r.name] = path.read_text()
        check_trim(r.name, parse_pairs(texts[r.name]), r.cl, controls, texts[r.name])
    return SessionOutput(proc.stdout, texts)
