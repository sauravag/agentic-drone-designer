"""The Results summary's KPI tiles and gate lines, and the Streamlit-parity tables and texts, for the run JSON.
Every figure is a presenter's own text; a tile whose value is missing is left out. The keys these helpers feed
(`critic_iterations`, the electrical tables, `avionics_notes`, chart and file text) are optional for records older
than Phase 4. Kept free of Streamlit."""
import logging
from typing import Any, Final, Mapping, Optional, Sequence

from src.agent.critic_text import iteration_label
from src.api.tables import pairs, table
from src.ui.agent_service import AgentRunView
from src.ui.electrical_presenters import (avionics_note_lines, link_budget_rows, pod_rows, power_budget_rows,
                                          power_module_gap_of, wiring_rows)
from src.ui.gate_text import gate_sentence
from src.ui.presenters import aero_rows, booked_payload_power_w, gate_rows, sizing_summary
from src.ui.results_summary import parts_cost_text, time_on_station_text

logger = logging.getLogger(__name__)
KpiTile = dict[str, Optional[str]]
NO_VSPAERO_DETAIL: Final[str] = "sized (no VSPAERO run)"
LD_SYMBOL: Final[str] = "L/D"
GATE_TITLES: Final[dict[str, str]] = {
    "static_margin": "Static margin", "lift_to_drag": "Lift-to-drag vs VSPAERO",
    "collisions_and_group": "Collisions and size class", "reserve": "Energy reserve",
    "as_built_agreement": "As-built mass agreement", "pipeline": "Design run", "wing_capacity": "Wing spar capacity",
    "flutter": "Flutter margin", "flight_gust": "Gust and crosswind flight"}


def gate_title(name: str) -> str:
    return GATE_TITLES.get(name, name.replace("_", " ").capitalize())


def _tile(label: str, value: Optional[str], detail: Optional[str] = None) -> Optional[KpiTile]:
    return None if value is None else {"label": label, "value": value, "detail": detail}


def _as_built_detail(view: AgentRunView) -> Optional[str]:
    cad = view.cad
    if cad is None or cad.kit_mass_kg is None:
        return None
    return f"as built {cad.as_built_mass_kg:.2f} kg"


def _cruise_tile(view: AgentRunView, s: dict[str, str]) -> Optional[KpiTile]:
    measured = None if view.aero is None else next(
        (row["Value"] for row in aero_rows(view.aero) if row["Symbol"] == LD_SYMBOL), None)
    if measured is not None:  # VSPAERO's figure, with the sized one beside it
        return _tile("Cruise L/D", measured, f"sized {s['Cruise L/D']}" if "Cruise L/D" in s else None)
    return _tile("Cruise L/D", s.get("Cruise L/D"), NO_VSPAERO_DETAIL)


def kpi_tiles(view: AgentRunView) -> list[KpiTile]:
    """The headline tiles in display order; none without a sizing."""
    if view.sizing is None:
        return []
    s = dict(sizing_summary(view.sizing))
    span_detail = f"AR {s['Aspect ratio']} · {s['Wing area']}" if "Aspect ratio" in s and "Wing area" in s else None
    stall = s.get("Stall speed (SL)")
    tiles = [_tile("Take-off mass", s.get("MTOW"), _as_built_detail(view)),
             _tile("Wingspan", s.get("Wingspan"), span_detail),
             _tile("On station", time_on_station_text(view)),
             _tile("Loiter speed", s.get("Loiter speed"), f"stall {stall}" if stall else None),
             _cruise_tile(view, s),
             _tile("Parts cost", parts_cost_text(view))]
    return [tile for tile in tiles if tile is not None]


def gate_lines(view: AgentRunView) -> list[dict[str, str]]:
    """One line per gate, in order: its status and raw detail from the table, plus the plain sentence."""
    rows = gate_rows(view.gates)
    return [{"name": row["Gate"], "title": gate_title(row["Gate"]), "status": row["Status"],
             "sentence": gate_sentence(gate, view), "detail": row["Detail"]}
            for gate, row in zip(view.gates, rows)]


CRITIC_COLUMNS: Final[tuple[str, ...]] = ("Iteration", "Failed gates", "Changes", "Summary")
QUANTITY_COLUMNS: Final[tuple[str, str]] = ("Quantity", "Value")
BYTES_PER_KB: Final[int] = 1024
BYTES_PER_MB: Final[int] = 1024 ** 2


def _string_items(entry: Mapping[str, Any], key: str) -> list[str]:
    """The string items of an entry's list field; a null, non-list or non-string item is dropped with a warning."""
    value = entry.get(key, [])
    items = value if isinstance(value, list) else []
    strings = [item for item in items if isinstance(item, str)]
    if not isinstance(value, list) or len(strings) != len(items):
        logger.warning("critic log entry %r: %r is not a list of strings; showing its string items only",
                       entry.get("iteration"), key)
    return strings


def critic_iteration_rows(log: Sequence[Mapping[str, Any]]) -> list[dict[str, str]]:
    """One row per critic pass, as the Streamlit critic tab prints them (`presenters.critic_rows(log,
    with_summary=True)`: the pass SITL sent back is "<n> (after the simulated flight)", `iteration_label`); never raises
    on a malformed entry."""
    return [dict(zip(CRITIC_COLUMNS, (
        str(iteration_label({**entry, "iteration": entry.get("iteration", "")})),  # a missing one stays blank
        ", ".join(_string_items(entry, "failed")) or "-",
        "; ".join(_string_items(entry, "changes")) or "-", str(entry.get("summary", ""))))) for entry in log]


def _has_electrical_inputs(view: AgentRunView) -> bool:
    sizing = view.sizing
    return (view.bom is not None and view.requirements is not None and sizing is not None
            and sizing.avionics_set is not None)


def electrical_tables(view: AgentRunView) -> dict[str, Optional[dict[str, Any]]]:
    """The link budget, power budget and wiring/pod tables; all None without a parts list, requirements and
    named avionics (the Streamlit panel then shows nothing)."""
    if not _has_electrical_inputs(view):
        return {"link_budget": None, "power_budget": None, "wiring_pod": None}
    sizing, req, aset, cad = view.sizing, view.requirements, view.sizing.avionics_set, view.cad
    return {"link_budget": pairs(link_budget_rows(req, aset), QUANTITY_COLUMNS),
            "power_budget": table(power_budget_rows(aset, booked_payload_power_w(req), sizing.avionics_power_w)),
            "wiring_pod": pairs([*wiring_rows(sizing, cad), *pod_rows(sizing, cad)], QUANTITY_COLUMNS)}


def avionics_notes(view: AgentRunView) -> Optional[list[str]]:
    """The avionics notes under the same rule as `electrical_tables`."""
    if not _has_electrical_inputs(view):
        return None
    return avionics_note_lines(view.bom, view.sizing.regulated_rails, view.cost,
                               power_module_gap=power_module_gap_of(view.sizing))


def mass_item_label(item: str) -> str:
    return item.replace("_", " ").capitalize()


def mass_text(mass_kg: float) -> str:
    return f"{mass_kg:.2f} kg"


def file_size_text(n: int) -> str:
    if n < BYTES_PER_KB:
        return f"{n} B"
    if n < BYTES_PER_MB:
        return f"{n / BYTES_PER_KB:.1f} kB"
    return f"{n / BYTES_PER_MB:.1f} MB"
