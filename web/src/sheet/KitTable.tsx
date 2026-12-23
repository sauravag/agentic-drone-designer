import { useEffect, useRef, useState } from "react";

import type { KitCell, KitColumn, KitLimits, KitRow, KitTableSpec } from "../api/types";
import { formatInputNumber } from "../format/number";
import { KIT_NOUNS, kitAddRowId, kitErrorId, kitErrorKey, kitInputId, type KitTableKey } from "./kitModel";
import { CELL_CHARS, NumberInput } from "./NumberInput";
import { changedOrigin, DEFAULT_WORDS, type ControlProps, type SectionWords } from "./SheetRow";
import { TextInput } from "./TextInput";

export interface KitTableProps {
  table: KitTableSpec;
  rows: readonly KitRow[];
  limits: KitLimits;
  onChange: (rows: KitRow[]) => void;
  changed?: boolean;
  words?: SectionWords;
  /** The kit's errors; the table shows its own, its rows' and its cells' (see `kitErrorKey`). */
  errors: ReadonlyMap<string, string>;
}

/** "Tube 2 ID (mm) must be a number" for a message that goes on, "Tube 2 ID (mm): Enter a number." for a sentence. */
function cellErrorText(name: string, message: string): string {
  return `${name}${/^[a-z]/.test(message) ? " " : ": "}${message}`;
}

/**
 * An id per row that stays with it, so what is typed in a row never shows in the one that takes its place. Rows are
 * added and removed here together with their ids; when the rows change from outside (a reset), the ids are fitted to
 * them.
 */
function useRowIds(count: number) {
  const [ids, setIds] = useState<number[]>(() => Array.from({ length: count }, (_, index) => index));
  const nextId = Math.max(-1, ...ids) + 1;
  const fitted = Array.from({ length: count }, (_, index) => ids[index] ?? nextId + index - ids.length);
  if (ids.length !== count) setIds(fitted);
  return {
    ids: fitted,
    add: (): void => setIds([...ids, nextId]),
    remove: (index: number): void => setIds(ids.filter((_, i) => i !== index)),
  };
}

interface CellProps extends ControlProps {
  column: KitColumn;
  label: string;
  value: KitCell;
  maxLength: number;
  onCommit: (value: KitCell) => void;
}

function Cell({ column, value, maxLength, ...input }: CellProps) {
  // A blank cell is allowed, so text that is no number is kept as text: a blank row is skipped, a bad one must not be.
  if (column.kind === "number") {
    return <NumberInput {...input} boxChars={CELL_CHARS} value={value === "" ? null : value}
      text={typeof value === "number" ? formatInputNumber(value, { format: null }, true) : ""}
      onUnreadable={input.onCommit} />;
  }
  return <TextInput {...input} value={typeof value === "string" ? value : ""} maxLength={maxLength} wraps />;
}

interface StockRowProps extends Pick<KitTableProps, "errors" | "limits"> {
  table: KitTableKey;
  index: number;
  columns: readonly KitColumn[];
  row: KitRow;
  onCell: (column: string, value: KitCell) => void;
  onRemove: () => void;
}

const rowName = (table: KitTableKey, index: number): string => `${KIT_NOUNS[table]} ${index + 1}`;
const removeId = (table: KitTableKey, index: number): string => `${kitInputId(kitErrorKey(table, index))}-remove`;

function StockRow({ table, index, columns, row, errors, limits, onCell, onRemove }: StockRowProps) {
  const name = rowName(table, index);
  const rowKey = kitErrorKey(table, index);
  return (
    <tr>
      <th scope="row">{index + 1}</th>
      {columns.map((column, at) => {
        const key = kitErrorKey(table, index, at);
        // The cell's own error, and the row's when it is about all its cells.
        const describedBy = [key, rowKey].filter((k) => errors.has(k)).map(kitErrorId).join(" ");
        return (
          <td key={column.name}>
            <Cell id={kitInputId(key)} column={column} label={`${name} ${column.name}`} value={row[column.name] ?? null}
              maxLength={limits.cell_chars} invalid={describedBy !== ""} describedBy={describedBy}
              onCommit={(value) => onCell(column.name, value)} />
          </td>
        );
      })}
      <td>
        <button type="button" id={removeId(table, index)} className="kit-remove" aria-label={`Remove ${name}`}
          onClick={onRemove}>
          <span aria-hidden="true">×</span>
        </button>
      </td>
    </tr>
  );
}

type StockErrorsProps = Pick<KitTableProps, "table" | "rows" | "errors">;

/** Under the table, so its rows stay stock: the table's error, then each row's and cell's by name. */
function StockErrors({ table: { key, columns }, rows, errors }: StockErrorsProps) {
  const named = rows.flatMap((_, index) => [
    { errorKey: kitErrorKey(key, index), text: (message: string) => `${rowName(key, index)}: ${message}` },
    ...columns.map(({ name }, at) => ({ errorKey: kitErrorKey(key, index, at),
      text: (message: string) => cellErrorText(`${rowName(key, index)} ${name}`, message) })),
  ]);
  return (
    <>
      {errors.has(key) && <p id={kitErrorId(key)} className="sheet-error">{errors.get(key)}</p>}
      {named.filter(({ errorKey }) => errors.has(errorKey)).map(({ errorKey, text }) => (
        <p key={errorKey} id={kitErrorId(errorKey)} className="sheet-error">{text(errors.get(errorKey)!)}</p>
      ))}
    </>
  );
}

/** One stock table: a row per stock, every cell named by its row and column. The server checks what is in it. */
export function KitTable(props: KitTableProps) {
  const { table, rows, limits, onChange, changed = false, words = DEFAULT_WORDS, errors } = props;
  const { columns } = table;
  const tableId = kitInputId(table.key);
  const titleId = `${tableId}-title`;
  const helpId = `${tableId}-help`;
  const addId = kitAddRowId(table.key);
  const fullId = `${tableId}-full`;
  const { ids, add, remove } = useRowIds(rows.length);
  const isFull = rows.length >= limits.table_rows;

  // The control to focus once the row it is in has been drawn, or the removed one has gone.
  const focusNext = useRef<string | null>(null);
  useEffect(() => {
    if (focusNext.current === null) return;
    document.getElementById(focusNext.current)?.focus();
    focusNext.current = null;
  }, [rows]);

  const onAdd = (): void => {
    if (isFull) return;
    focusNext.current = kitInputId(kitErrorKey(table.key, rows.length, 0));
    add();
    onChange([...rows, Object.fromEntries(columns.map(({ name }) => [name, null]))]);
  };
  const onRemove = (index: number): void => {
    // The next row moves up into this one's place.
    focusNext.current = index === rows.length - 1 ? addId : removeId(table.key, index);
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
      <table className="kit-table" aria-labelledby={titleId}
        aria-describedby={errors.has(table.key) ? `${helpId} ${kitErrorId(table.key)}` : helpId}>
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
            <StockRow key={ids[index]} table={table.key} index={index} columns={columns} row={row} errors={errors}
              limits={limits} onCell={(column, value) => onCell(index, column, value)}
              onRemove={() => onRemove(index)} />
          ))}
        </tbody>
      </table>
      <StockErrors table={table} rows={rows} errors={errors} />
      {/* aria-disabled, not disabled: it stays in the Tab order with its reason. */}
      <button type="button" id={addId} className="assumptions-reset" aria-label={`Add row to ${table.title}`}
        aria-disabled={isFull ? true : undefined} aria-describedby={isFull ? fullId : undefined} onClick={onAdd}>
        Add row
      </button>
      {isFull && <p id={fullId} className="assumptions-help">{`A table takes at most ${limits.table_rows} rows.`}</p>}
    </fieldset>
  );
}
