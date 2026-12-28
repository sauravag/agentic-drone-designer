"""Run AVL on a dumped design: trimmed cruise, trimmed near-stall and at stall, stability derivatives, strip loads and
the eigenmodes, at several lattice densities (convergence) and with sensitivity variants. Standard library only.

    python3 avl_run.py <avl_binary> <design_json> <work_dir> <out_json>

Every trim is level flight at the app's as-built mass: alpha -> CL = m g / (q S), aileron -> Cl = 0, pitch control
-> Cm = 0, yaw control -> Cn = 0. Cases: cruise at the app's cruise speed; near stall at CL = CL_max / 1.1^2 (1.1 V_s
at the as-built mass); stall at CL = CL_max (the app's 3D CL_max; AVL is linear, so this is the control demand there,
not a stall prediction).
"""

import json
import math
import re
import subprocess
import sys
import time
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any, Final

from avl_model import G_MS2, Mesh, Options, write_model

MESHES: Final[tuple[Mesh, ...]] = (Mesh(4, 12), Mesh(6, 20), Mesh(8, 32), Mesh(12, 48), Mesh(16, 72))
BASE_MESH: Final[Mesh] = Mesh(12, 48)
NEAR_STALL_SPEED_FACTOR: Final[float] = 1.1
TIMEOUT_S: Final[float] = 120.0
NUMBER: Final[str] = r"-?\d+\.?\d*(?:[eE][-+]?\d+)?"
PAIR: Final[re.Pattern[str]] = re.compile(rf"([A-Za-z][\w']*)\s*=\s*({NUMBER})")
MODE_HEAD: Final[re.Pattern[str]] = re.compile(rf"mode\s+(\d+):\s+({NUMBER})\s+({NUMBER})")
COMPONENT: Final[re.Pattern[str]] = re.compile(rf"(u|v|w|p|q|r|the|phi)\s*:\s*({NUMBER})\s+({NUMBER})")
LATERAL: Final[frozenset[str]] = frozenset({"v", "p", "r", "phi"})


@dataclass(frozen=True)
class Case:
    name: str
    cl: float
    speed_ms: float


def trim_cases(d: dict[str, Any]) -> tuple[Case, ...]:
    m, s, w = d["mass"], d["speeds"], d["wing"]
    weight = m["mass_kg"] * G_MS2

    def at_cl(name: str, cl: float) -> Case:
        return Case(name, cl, math.sqrt(2 * weight / (s["rho"] * w["area_m2"] * cl)))

    v = s["v_cruise_ms"]
    cruise = Case("cruise", 2 * weight / (s["rho"] * v**2 * w["area_m2"]), v)
    return (cruise, at_cl("near_stall", s["cl_max"] / NEAR_STALL_SPEED_FACTOR**2), at_cl("stall", s["cl_max"]))


def keystrokes(d: dict[str, Any], case: Case, trailing_legs: bool) -> str:
    rho = d["speeds"]["rho"]
    keys = ["plop", "g", "", "mset", "0", "oper"]
    if trailing_legs:
        keys += ["o", "t", ""]
    keys += ["m", f"v {case.speed_ms:.6f}", f"d {rho:.6f}", f"g {G_MS2}", "",
             f"a c {case.cl:.6f}", "d1 rm 0", "d2 pm 0", "d3 ym 0", "x",
             "st", "st.txt", "fs", "fs.txt", "", "mode", "n", "", "quit"]
    return "\n".join(keys) + "\n"


def parse_pairs(text: str) -> dict[str, float]:
    """Every `name = value` in an AVL listing (the first occurrence of a name wins)."""
    found: dict[str, float] = {}
    for key, value in PAIR.findall(text):
        found.setdefault(key, float(value))
    return found


def parse_modes(stdout: str) -> list[dict[str, Any]]:
    """Eigenvalues with their eigenvector components, each tagged lateral or longitudinal by where its vector lies."""
    modes: list[dict[str, Any]] = []
    text = stdout[stdout.rfind("Run case  1:"):]
    blocks = re.split(r"\n\s*(?=mode\s+\d+:)", text)
    for block in blocks:
        head = MODE_HEAD.search(block)
        if head is None:
            continue
        mags = {k: math.hypot(float(a), float(b)) for k, a, b in COMPONENT.findall(block)}
        lat = sum(v for k, v in mags.items() if k in LATERAL)
        lon = sum(v for k, v in mags.items() if k not in LATERAL)
        modes.append({"re": float(head.group(2)), "im": float(head.group(3)),
                      "axis": "lateral" if lat > lon else "longitudinal"})
    return modes


def parse_apparent(stdout: str) -> dict[str, float]:
    """AVL's apparent (air) mass and inertia, as it lists them after reading the mass file (geometry axes)."""
    block = stdout[stdout.find("Apparent mass, inertia"):]
    rows = [[float(v) for v in re.findall(NUMBER, line.split("|")[1])]
            for line in block.splitlines()[1:12] if line.count("|") == 2]
    (mxx, mxy, mxz), (myy, myz), (mzz,), (ixx, ixy, ixz), (iyy, iyz), (izz,) = rows
    return {"mxx": mxx, "myy": myy, "mzz": mzz, "ixx": ixx, "iyy": iyy, "izz": izz, "ixz": -ixz}


def parse_strips(text: str) -> dict[str, list[dict[str, float]]]:
    """Strip y, z, chord and local cl for each surface in an FS listing."""
    surfaces: dict[str, list[dict[str, float]]] = {}
    current: str = ""
    for line in text.splitlines():
        head = re.match(r"\s*Surface #\s*\d+\s+(.+?)\s*$", line)
        if head:
            current = head.group(1)
            surfaces[current] = []
            continue
        cols = line.split()
        if current and len(cols) == 15 and cols[0].isdigit():
            surfaces[current].append({"y": float(cols[2]), "z": float(cols[3]), "chord": float(cols[4]),
                                      "cl": float(cols[9])})
    return surfaces


def run_case(binary: Path, design_json: Path, work: Path, opts: Options, case: Case,
             trailing_legs: bool = False) -> dict[str, Any]:
    d = json.loads(design_json.read_text())
    work.mkdir(parents=True, exist_ok=True)
    for old in ("st.txt", "fs.txt"):
        (work / old).unlink(missing_ok=True)
    write_model(design_json, work, "m", opts)
    start = time.perf_counter()
    proc = subprocess.run([str(binary), "m"], input=keystrokes(d, case, trailing_legs), cwd=work, text=True,
                          capture_output=True, timeout=TIMEOUT_S)
    seconds = time.perf_counter() - start
    st_file = work / "st.txt"
    if not st_file.exists():
        raise RuntimeError(f"AVL wrote no ST file in {work}; stdout tail:\n{proc.stdout[-2000:]}")
    return {"case": asdict(case), "options": {**asdict(opts), "trailing_legs": trailing_legs}, "seconds": seconds,
            "st": parse_pairs(st_file.read_text()), "strips": parse_strips((work / "fs.txt").read_text()),
            "modes": parse_modes(proc.stdout), "apparent": parse_apparent(proc.stdout)}


def study(binary: Path, design_json: Path, work_dir: Path) -> dict[str, Any]:
    d = json.loads(design_json.read_text())
    cases = trim_cases(d)
    base = Options(BASE_MESH)
    out: dict[str, Any] = {"case": d["case"], "binary": str(binary), "base_mesh": asdict(BASE_MESH)}
    out["convergence"] = [run_case(binary, design_json, work_dir / f"conv_{m.n_chord}x{m.n_span_wing}",
                                   replace(base, mesh=m), cases[0]) for m in MESHES]
    out["trims"] = {c.name: run_case(binary, design_json, work_dir / f"trim_{c.name}", base, c) for c in cases}
    z_wing = d["wing"]["z_root_m"]
    variants = {"with_body": (replace(base, with_body=True), False),
                "z_cg_at_wing_root": (replace(base, z_cg_m=z_wing), False),
                "no_tail_incidence": (replace(base, tail_incidence=False), False),
                "trailing_leg_forces": (base, True)}
    out["variants"] = {name: {c.name: run_case(binary, design_json, work_dir / f"{name}_{c.name}", o, c, legs)
                              for c in cases[:2]} for name, (o, legs) in variants.items()}
    return out


def main(argv: list[str]) -> None:
    if len(argv) != 4:
        raise SystemExit("usage: avl_run.py <avl_binary> <design_json> <work_dir> <out_json>")
    binary, design, work, out = (Path(a) for a in argv)
    start = time.perf_counter()
    result = study(binary.resolve(), design.resolve(), work.resolve())
    result["total_seconds"] = time.perf_counter() - start
    out.write_text(json.dumps(result, indent=1) + "\n")
    print(f"[Tool] avl_run: {result['case']} done in {result['total_seconds']:.1f} s -> {out}")


if __name__ == "__main__":
    main(sys.argv[1:])
