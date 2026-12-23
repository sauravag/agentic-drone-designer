import { useEffect, useRef, useState } from "react";

import type { KitCell, KitColumn, KitRow, KitTableSpec } from "../api/types";
import { KIT_NOUNS, kitInputId } from "./kitModel";
import { NumberInput } from "./NumberInput";
import { changedOrigin, DEFAULT_WORDS, type ControlProps, type SectionWords } from "./SheetRow";
import { TextInput } from "./TextInput";

export interface KitTableProps {
  table: KitTableSpec;
  rows: readonly KitRow[];
  onChange: (rows: KitRow[]) => void;
  changed?: boolean;
  words?: SectionWords;
  /** What is wrong with the table as a whole. */
  error?: string | null;
  /** What is wrong with a row, by its index. */
  rowErrors?: ReadonlyMap<number, string>;
}

const NO_ROW_ERRORS: ReadonlyMap<number, string> = new Map();

/** Whether the row's error is about this cell: it starts with the column's name, or names none and is about them all. */
function isErrorOn(column: KitColumn, columns: readonly KitColumn[], error: string | null): boolean {
  if (error === null) return false;
  const named = columns.find(({ name }) => error.startsWith(`${name} `));
  return named === undefined || named === column;
}

/**
 * An id per row that stays with it, so what is typed in a row never shows in the one that takes its place. Rows are
 * added and removed here together with their ids; when the rows change from outside (a reset), the ids are fitted to them.
 */
function useRowIds(count: number) {
  const [ids, setIds] = useState<number[]>(() => Array.from({ length: count }, (_, index) => index));
  const nextId = Math.max(-1, ...ids) + 1;
  const fitted = Array.from({ length: count }, (_, index) => ids[index] ?? nextId + index - ids.length);
  if (ids.length !== count) setIds(fitted);
  return {
    ids: fitted,
    nextId,
    add: (): void => setIds([...ids, nextId]),
    remove: (index: number): void => setIds(ids.filter((_, i) => i !== index)),
  };
}

interface CellProps extends ControlProps {
  column: KitColumn;
  label: string;
  value: KitCell;
  onCommit: (value: KitCell) => void;
}

function Cell({ column, value, ...input }: CellProps) {
  if (column.kind === "number") return <NumberInput {...input} value={typeof value === "number" ? value : null} format={null} />;
  return <TextInput {...input} value={typeof value === "string" ? value : ""} maxLength={null} wraps />;
}

interface StockRowProps {
  /** The start of the row's element ids. */
  id: string;
  number: number;
  noun: string;
  columns: readonly KitColumn[];
  row: KitRow;
  error: string | null;
  onCell: (column: string, value: KitCell) => void;
  onRemove: () => void;
}

const cellId = (rowId: string, column: number): string => `${rowId}-${column}`;
const removeId = (rowId: string): string => `${rowId}-remove`;
const rowErrorId = (rowId: string): string => `${rowId}-error`;

function StockRow({ id, number, noun, columns, row, error, onCell, onRemove }: StockRowProps) {
  return (
    <tr>
      <th scope="row">{number}</th>
      {columns.map((column, index) => {
        const invalid = isErrorOn(column, columns, error);
        return (
          <td key={column.name}>
            <Cell id={cellId(id, index)} column={column} label={`${noun} ${number} ${column.name}`}
              value={row[column.name] ?? null} invalid={invalid} describedBy={invalid ? rowErrorId(id) : ""}
              onCommit={(value) => onCell(column.name, value)} />
          </td>
        );
      })}
      <td>
        <button type="button" id={removeId(id)} className="kit-remove" aria-label={`Remove ${noun} ${number}`}
          onClick={onRemove}>
          <span aria-hidden="true">×</span>
        </button>
      </td>
    </tr>
  );
}

/** One stock table: a row per stock, every cell named by its row and column. The server checks what is in it. */
export function KitTable(props: KitTableProps) {
  const { table, rows, onChange, changed = false, words = DEFAULT_WORDS, error = null, rowErrors = NO_ROW_ERRORS } = props;
  const { columns } = table;
  const noun = KIT_NOUNS[table.key];
  const tableId = kitInputId(table.key);
  const titleId = `${tableId}-title`;
  const helpId = `${tableId}-help`;
  const errorId = `${tableId}-error`;
  const addId = `${tableId}-add`;
  const { ids, nextId, add, remove } = useRowIds(rows.length);
  const rowElementId = (id: number): string => `${tableId}-${id}`;

  // The control to focus once the row it is in has been drawn, or the removed one has gone.
  const focusNext = useRef<string | null>(null);
  useEffect(() => {
    if (focusNext.current === null) return;
    document.getElementById(focusNext.current)?.focus();
    focusNext.current = null;
  }, [rows]);

  const onAdd = (): void => {
    focusNext.current = cellId(rowElementId(nextId), 0);
    add();
    onChange([...rows, Object.fromEntries(columns.map(({ name }) => [name, null]))]);
  };
  const onRemove = (index: number): void => {
    const next = ids[index + 1];
    focusNext.current = next === undefined ? addId : removeId(rowElementId(next));
    remove(index);
    onChange(rows.filter((_, i) => i !== index));
  };
  const onCell = (index: number, column: string, value: KitCell): void =>
    onChange(rows.map((row, i) => (i === index ? { ...row, [column]: value } : row)));

  const { origin, originText } = changedOrigin(changed, words);
  return (
    <fieldset className="assumptions-group kit-stock" data-origin={origin}>
      <legend>
        <span id={titleId}>{table.title}</span> <span className="sheet-origin">{originText}</span>
      </legend>
      <p id={helpId} className="assumptions-help">{table.help}</p>
      <table className="kit-table" aria-labelledby={titleId} aria-describedby={error === null ? helpId : `${helpId} ${errorId}`}>
        <colgroup>
          <col className="kit-col-row" />
          {columns.map(({ name, kind }) => <col key={name} className={`kit-col-${kind}`} />)}
          <col className="kit-col-remove" />
        </colgroup>
        <thead>
          <tr>
            <th scope="col"><span className="visually-hidden">Row</span></th>
            {columns.map(({ name }) => <th key={name} scope="col">{name}</th>)}
            <th scope="col"><span className="visually-hidden">Remove</span></th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => (
            <StockRow key={ids[index]} id={rowElementId(ids[index]!)} number={index + 1} noun={noun} columns={columns}
              row={row} error={rowErrors.get(index) ?? null} onCell={(column, value) => onCell(index, column, value)}
              onRemove={() => onRemove(index)} />
          ))}
        </tbody>
      </table>
      {error !== null && <p id={errorId} className="sheet-error">{error}</p>}
      {/* Under the table, so its rows stay stock; each cell concerned has its row's error as its description. */}
      {[...rowErrors].map(([index, text]) => (
        <p key={ids[index]} id={rowErrorId(rowElementId(ids[index]!))} className="sheet-error">
          {`${noun} ${index + 1}: ${text}`}
        </p>
      ))}
      <button type="button" id={addId} className="assumptions-reset" aria-label={`Add row to ${table.title}`} onClick={onAdd}>
        Add row
      </button>
    </fieldset>
  );
}
