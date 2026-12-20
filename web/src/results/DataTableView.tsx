import { useRef, useState } from "react";
import type { DataTable } from "../api/types";
import "./DataTable.css";
import "./Results.css";

export const TABLE_PAGE_ROWS = 100;
export const EMPTY_TABLE_TEXT = "Nothing to list.";

export function showAllLabel(count: number): string {
  return `Show all ${count} rows`;
}

/** Pad a short row with empty cells and drop extras so every row matches the header. */
function fitRow(row: string[], width: number): string[] {
  return Array.from({ length: width }, (_, i) => row[i] ?? "");
}

interface DataTableViewProps {
  table: DataTable;
  caption: string;
  /** Key-value tables: the first cell of each row names the row. */
  rowHeaders?: boolean;
}

/** A table of text cells. Only the first TABLE_PAGE_ROWS rows are in the DOM until "Show all" is pressed. */
// Rows are keyed by index: the lists are static and only grow when "Show all" is pressed, never reordered.
// "Show all" has no second limit: results tables are hundreds of rows, and traces are charts, not tables.
export function DataTableView({ table, caption, rowHeaders = false }: DataTableViewProps) {
  const [isExpanded, setIsExpanded] = useState(false);
  const regionRef = useRef<HTMLDivElement>(null);
  const total = table.rows.length;
  const isCapped = !isExpanded && total > TABLE_PAGE_ROWS;
  const shown = isCapped ? table.rows.slice(0, TABLE_PAGE_ROWS) : table.rows;

  function showAll() {
    setIsExpanded(true);
    // The button unmounts, so hand focus to the region it controlled.
    regionRef.current?.focus();
  }

  return (
    <div className="table-block">
      <div ref={regionRef} role="region" aria-label={caption} tabIndex={0} className="table-scroll">
        {total === 0 ? (
          <p className="table-empty">{EMPTY_TABLE_TEXT}</p>
        ) : (
          <table className="data-table">
            <caption>{caption}</caption>
            <thead>
              <tr>{table.columns.map((c, i) => <th key={i} scope="col">{c}</th>)}</tr>
            </thead>
            <tbody>
              {shown.map((row, r) => (
                <tr key={r}>
                  {fitRow(row, table.columns.length).map((cell, c) =>
                    rowHeaders && c === 0
                      ? <th key={c} scope="row">{cell}</th>
                      : <td key={c}>{cell}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      {isCapped && <button type="button" className="table-show-all" onClick={showAll}>{showAllLabel(total)}</button>}
    </div>
  );
}

/** A plain list of text lines; nothing when there are none. */
export function TextList({ items, label }: { items: string[]; label: string }) {
  if (items.length === 0) return null;
  return <ul aria-label={label} className="text-list">{items.map((item, i) => <li key={i}>{item}</li>)}</ul>;
}
