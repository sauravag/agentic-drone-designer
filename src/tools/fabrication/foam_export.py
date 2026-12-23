"""Files and build-sheet text for the EPP foam parts of a kit (spec 6.7), written beside the plywood kit's.

Per foam part `kit/foam/<label>.step` (the solid in the aircraft frame, metres, channel and pockets included, as in
`assembly.step`); per panel and control surface also `<label>-root.dxf` and `<label>-tip.dxf`, the section at each end
in millimetres as `kit_export`'s cut sheets are (same writer helpers, `kit_dxf`, R2010): the outline on CUT_OUTER, the
spar channel (and any other hole) on CUT_INNER, the hinge line on HINGE where the part has one, and a chord reference
line (leading to trailing edge of the section it was cut from, x = 0 at the leading edge: a profile is in its section's
own frame, `FoamPart`) on CHORD_REF. A kit with no foam writes none of this.

The build sheet gets three extra sections after the plywood ones: the foam-parts table, the assembly steps and the
flagged assumptions (`foam_assumptions`). A part in several pieces (a belly pad a belly window splits) has no single
span in the table: a note under it gives each piece's x range and length, and the assembly step names the pieces and
the windows between them.
"""

from pathlib import Path
from typing import Final, Optional, Sequence

import build123d as bd
import ezdxf
from ezdxf import colors

from src.schemas.fabrication import FabricationSettings
from src.schemas.kit_files import FOAM_SUBDIR
from src.tools.fabrication.foam_assumptions import epp_estimates
from src.tools.fabrication.foam_parts import BELLY_LABEL, HINGE_BEVEL_DEG, RUNNER_LABELS
from src.tools.fabrication.belly_window import BellyWindow
from src.tools.fabrication.kit import FoamPart, Kit, KitUnavailable
from src.tools.fabrication.kit_dxf import LAYER_CUT_INNER, LAYER_CUT_OUTER, add_wire, new_cut_document
from src.tools.fabrication.wing_load_test import STAND_TITLE
from src.units import MM_PER_M

__all__ = ["FOAM_SECTIONS", "foam_sections", "remove_foam_files", "write_foam_files"]

STEP_SUFFIX: Final[str] = ".step"
DXF_SUFFIX: Final[str] = ".dxf"
ROOT_SUFFIX: Final[str] = "-root"
TIP_SUFFIX: Final[str] = "-tip"
LAYER_HINGE: Final[str] = "HINGE"
LAYER_CHORD_REF: Final[str] = "CHORD_REF"
FOAM_LAYER_COLOURS: Final[dict[str, int]] = {LAYER_HINGE: colors.GREEN, LAYER_CHORD_REF: colors.MAGENTA}
FOAM_SECTIONS: Final[tuple[str, ...]] = ("Foam parts", "Foam assembly", "Foam assumptions")
CM3_PER_M3: Final[float] = 1e6
G_PER_KG: Final[float] = 1e3
PANEL_KINDS: Final[tuple[str, ...]] = ("panel", "control_surface")
BLOCK_KINDS: Final[tuple[str, ...]] = ("nose_block", "belly_pad")
ASSEMBLY_STEPS: Final[tuple[str, ...]] = (
    "Check each panel's spar channel is clear and that the carbon spar slides through every segment of the panel.",
    "Slide the segments of each wing half and tail panel onto its spar, root to tip, in label order "
    "(`FP-WR1`, `FP-WR2`, ...), and glue the faces where they meet with foam-safe glue.",
    "Glue the root face of each wing half to its plywood root rib, and the root face of each tail panel to its clamp "
    "plate or root block, as built. The wing root rib stays on the fuselage side and carries the wing pin and bolt.",
    "Hinge each control surface (`FC-...`) to its panel on top with tape along the hinge line; the lower edges are "
    "bevelled {bevel:g}° so the surface can move.",
    "Fit each aileron servo in its pocket in the wing half.",
    "Glue the belly pad `FB-BELLY`{pad_pieces} and the nose block `FB-NOSE` to the fuselage pod{after_test}, at the "
    "positions shown in the 3D viewer.",
)
SERVO_STEP_INDEX: Final[int] = 4  # the servo step in ASSEMBLY_STEPS, left out when no wing half has a servo pocket
AILERON_LABEL_PREFIX: Final[str] = "FC-W"  # a wing control surface: its half carries the servo pocket
GAP_TOL_M: Final[float] = 1e-4  # a window lies between two pieces to this tolerance (the cut faces are the window's)


def foam_dir(out_dir: Path) -> Path:
    return out_dir.joinpath(*FOAM_SUBDIR)


def _write_step(part: FoamPart, path: Path) -> Path:
    if not bd.export_step(part.solid, str(path), unit=bd.Unit.M):
        raise KitUnavailable(f"STEP export failed for foam part {part.label}: {path}")
    return path


def _add_line(doc: ezdxf.document.Drawing, start: tuple[float, float], end: tuple[float, float], layer: str) -> None:
    doc.modelspace().add_line(start, end, dxfattribs={"layer": layer})


def _write_profile(part: FoamPart, face: bd.Face, chord_m: float, path: Path) -> Path:
    """One end section as a DXF: outline, holes, chord reference line and (when the part has one) the hinge line."""
    doc = new_cut_document()
    for name, colour in FOAM_LAYER_COLOURS.items():
        doc.layers.add(name, color=colour)
    msp = doc.modelspace()
    add_wire(msp, face.outer_wire(), LAYER_CUT_OUTER)
    for wire in face.inner_wires():
        add_wire(msp, wire, LAYER_CUT_INNER)
    chord_mm = chord_m * MM_PER_M
    _add_line(doc, (0.0, 0.0), (chord_mm, 0.0), LAYER_CHORD_REF)
    if part.hinge_fraction is not None:
        box = face.bounding_box()
        hinge_mm = part.hinge_fraction * chord_mm
        _add_line(doc, (hinge_mm, box.min.Y * MM_PER_M), (hinge_mm, box.max.Y * MM_PER_M), LAYER_HINGE)
    doc.saveas(path)
    return path


def _part_files(part: FoamPart, folder: Path) -> list[Path]:
    paths = [_write_step(part, folder / f"{part.label}{STEP_SUFFIX}")]
    if part.root_profile is not None and part.tip_profile is not None:
        for suffix, face, chord in ((ROOT_SUFFIX, part.root_profile, part.root_chord_m),
                                    (TIP_SUFFIX, part.tip_profile, part.tip_chord_m)):
            paths.append(_write_profile(part, face, chord, folder / f"{part.label}{suffix}{DXF_SUFFIX}"))
    return paths


def write_foam_files(foam: Sequence[FoamPart], out_dir: Path) -> tuple[Path, ...]:
    """The STEP and profile DXFs of `foam` under `out_dir/kit/foam/`, any earlier run's first removed. Nothing is
    written (and no folder made) for no foam."""
    remove_foam_files(out_dir)
    if not foam:
        return ()
    folder = foam_dir(out_dir)
    folder.mkdir(parents=True, exist_ok=True)
    return tuple(path for part in foam for path in _part_files(part, folder))


def remove_foam_files(out_dir: Path) -> None:
    """Delete an earlier run's foam STEP and DXF files, and the folder when that leaves it empty."""
    folder = foam_dir(out_dir)
    if not folder.is_dir():
        return
    for suffix in (STEP_SUFFIX, DXF_SUFFIX):
        for stale in folder.glob(f"*{suffix}"):
            stale.unlink()
    if not any(folder.iterdir()):
        folder.rmdir()


# ------------------------------------------------------------------------------------------ build sheet ---
def _mm_text(m: float) -> str:
    return f"{m * MM_PER_M:.1f}"


def _pieces(part: FoamPart) -> list[bd.Solid]:
    """The part's solids fore to aft (one for every part but a belly pad a window splits)."""
    return sorted(part.solid.solids(), key=lambda piece: piece.bounding_box().min.X)


def _windows_between(pieces: Sequence[bd.Solid], windows: Sequence[BellyWindow]) -> list[str]:
    """Labels of the windows in the gaps between consecutive pieces."""
    gaps = [(a.bounding_box().max.X, b.bounding_box().min.X) for a, b in zip(pieces, pieces[1:])]
    return [w.label for w in windows
            if any(w.x0_m >= lo - GAP_TOL_M and w.x1_m <= hi + GAP_TOL_M for lo, hi in gaps)]


def _pieces_note(part: FoamPart, windows: Sequence[BellyWindow]) -> str:
    pieces = _pieces(part)
    where = "; ".join(f"piece {k}: x = {_mm_text(b.min.X)}-{_mm_text(b.max.X)} mm, {_mm_text(b.size.X)} mm long"
                      for k, b in enumerate((p.bounding_box() for p in pieces), start=1))
    between = ", ".join(_windows_between(pieces, windows)) or "its cuts"
    return f"`{part.label}` is {len(pieces)} separate pieces, fore and aft of {between} (cut each on its own): {where}."


def _span_text(part: FoamPart) -> str:
    count = len(_pieces(part))
    return _mm_text(part.span_m) if count == 1 else f"{count} pieces"


def _foam_table(foam: Sequence[FoamPart], windows: Sequence[BellyWindow]) -> list[str]:
    header = ("Label", "Density (kg/m³)", "Volume (cm³)", "Mass (g)", "Span (mm)", "Root chord (mm)",
              "Tip chord (mm)", "Channel (mm)")
    rows = [(p.label, f"{p.density_kg_m3:g}", f"{p.volume_m3 * CM3_PER_M3:.1f}", f"{p.mass_kg * G_PER_KG:.1f}",
             _span_text(p), _mm_text(p.root_chord_m), _mm_text(p.tip_chord_m),
             _mm_text(p.channel_od_m) if p.channel_od_m > 0.0 else "-") for p in foam]
    lines = [f"| {' | '.join(header)} |", f"|{'|'.join('---' for _ in header)}|"]
    lines += [f"| {' | '.join(row)} |" for row in rows]
    notes = [_pieces_note(p, windows) for p in foam if len(_pieces(p)) > 1]
    total = sum(p.mass_kg for p in foam) * G_PER_KG
    return ["Blocks list their length as the span and their width as the chord; a channel of `-` means none.", "",
            *lines, "", *(f"- {note}" for note in notes), *([""] if notes else []), f"Foam mass: **{total:.1f} g**."]


def _pad_pieces_text(foam: Sequence[FoamPart], windows: Sequence[BellyWindow]) -> str:
    pad = next((p for p in foam if p.label == BELLY_LABEL), None)
    pieces = _pieces(pad) if pad is not None else []
    runners = [f"`{p.label}`" for p in foam if p.label in RUNNER_LABELS.values()]
    behind = f", behind it the runners {' and '.join(runners)}," if runners else ""
    if len(pieces) < 2:
        return behind
    between = ", ".join(_windows_between(pieces, windows)) or "its cuts"
    return f" ({len(pieces)} pieces, fore and aft of {between}){behind}"


def _assembly(kit: Kit) -> list[str]:
    """The numbered steps; the servo step only when the wing has ailerons (the servo pocket goes with them). The blocks
    go on after the sandbag test, when the sheet has one."""
    foam = kit.foam
    has_servo = any(p.label.startswith(AILERON_LABEL_PREFIX) for p in foam)
    steps = [s for i, s in enumerate(ASSEMBLY_STEPS) if has_servo or i != SERVO_STEP_INDEX]
    pad = _pad_pieces_text(foam, kit.windows)
    after = " after the sandbag test" if any(note.startswith(STAND_TITLE) for note in kit.notes) else ""
    return [f"{n}. {step.format(bevel=HINGE_BEVEL_DEG, pad_pieces=pad, after_test=after)}"
            for n, step in enumerate(steps, 1)]


def _density(foam: Sequence[FoamPart], kinds: Sequence[str]) -> Optional[float]:
    return next((p.density_kg_m3 for p in foam if p.kind in kinds), None)


def _assumptions(foam: Sequence[FoamPart], settings: FabricationSettings) -> list[str]:
    """The flagged estimates with the densities the kit used; a density with no part of its kind is left out."""
    panel, block = _density(foam, PANEL_KINDS), _density(foam, BLOCK_KINDS)
    return [f"- {estimate}" for estimate in epp_estimates(panel, block, settings)]


def foam_sections(kit: Kit, settings: FabricationSettings) -> list[tuple[str, list[str]]]:
    """The extra build-sheet sections of an EPP kit, (heading, body lines) in FOAM_SECTIONS order; none otherwise."""
    if not kit.foam:
        return []
    bodies = (_foam_table(kit.foam, kit.windows), _assembly(kit), _assumptions(kit.foam, settings))
    return list(zip(FOAM_SECTIONS, bodies, strict=True))
