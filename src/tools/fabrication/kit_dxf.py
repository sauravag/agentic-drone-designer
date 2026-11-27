"""DXF drawing helpers shared by the laser-kit cut sheets (`kit_export`) and the foam section profiles
(`foam_export`): millimetres, R2010, closed polylines with exact bulge arcs, a circle for a full-circle wire."""

from typing import Final, Sequence

import build123d as bd
import ezdxf
import numpy as np
from ezdxf import colors, units
from ezdxf.document import Drawing
from ezdxf.layouts import Modelspace

from src.tools.fabrication.kit_labels import CURVE_SAMPLES, ordered_edges
from src.units import MM_PER_M

__all__ = ["DXF_VERSION", "LAYER_COLOURS", "LAYER_CUT_INNER", "LAYER_CUT_OUTER", "LAYER_ENGRAVE", "add_wire",
           "new_cut_document"]

LAYER_CUT_OUTER: Final[str] = "CUT_OUTER"
LAYER_CUT_INNER: Final[str] = "CUT_INNER"
LAYER_ENGRAVE: Final[str] = "ENGRAVE"
LAYER_COLOURS: Final[dict[str, int]] = {LAYER_CUT_OUTER: colors.RED, LAYER_CUT_INNER: colors.BLUE,
                                        LAYER_ENGRAVE: colors.BLACK}
DXF_VERSION: Final[str] = "R2010"
METRIC_MEASUREMENT: Final[int] = 1  # $MEASUREMENT: 1 = metric


def new_cut_document() -> Drawing:
    """An empty millimetre drawing with the cut and engrave layers."""
    doc = ezdxf.new(DXF_VERSION)
    doc.units = units.MM
    doc.header["$MEASUREMENT"] = METRIC_MEASUREMENT
    for name, colour in LAYER_COLOURS.items():
        doc.layers.add(name, color=colour)
    return doc


def _mm(v: bd.Vector) -> tuple[float, float]:
    return v.X * MM_PER_M, v.Y * MM_PER_M


def _xy(v: bd.Vector) -> tuple[float, float]:
    return v.X, v.Y


def _is_circle(edges: Sequence[bd.Edge]) -> bool:
    return len(edges) == 1 and edges[0].geom_type == bd.GeomType.CIRCLE


def _bulge(edge: bd.Edge) -> float:
    """DXF bulge (tan of a quarter of the signed sweep; + is counter-clockwise) of a circular arc edge."""
    start, mid, end = (np.array(_xy(edge.position_at(t))) for t in (0.0, 0.5, 1.0))
    chord = end - start
    cross = chord[0] * (mid - start)[1] - chord[1] * (mid - start)[0]
    sagitta = abs(cross) / np.linalg.norm(chord)
    return float(-np.sign(cross) * 2.0 * sagitta / np.linalg.norm(chord))


def _edge_points(edge: bd.Edge) -> list[tuple[bd.Vector, float]]:
    """(point, bulge) vertices from the edge's start up to (not including) its end."""
    if edge.geom_type == bd.GeomType.LINE:
        return [(edge.position_at(0.0), 0.0)]
    if edge.geom_type == bd.GeomType.CIRCLE:
        return [(edge.position_at(0.0), _bulge(edge))]
    return [(edge.position_at(t), 0.0) for t in np.linspace(0.0, 1.0, CURVE_SAMPLES, endpoint=False)]


def add_wire(msp: Modelspace, wire: bd.Wire, layer: str) -> None:
    edges = ordered_edges(wire)
    if _is_circle(edges):
        msp.add_circle(_mm(edges[0].arc_center), edges[0].radius * MM_PER_M, dxfattribs={"layer": layer})
        return
    points = [(*_mm(p), bulge) for edge in edges for p, bulge in _edge_points(edge)]
    msp.add_lwpolyline(points, format="xyb", close=True, dxfattribs={"layer": layer})
