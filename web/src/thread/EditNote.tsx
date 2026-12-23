import { useEffect, useId, useRef } from "react";

import { formatFieldValue, formatNumberChange, lookOf } from "../format/number";
import type { EditChange, ThreadEntry } from "../mission/missionState";
import type { SheetModel } from "../sheet/sheetModel";

export interface EditNoteProps {
  entry: Extract<ThreadEntry, { kind: "edit" }>;
  model: SheetModel;
  canUndo: boolean;
  onUndo: () => void;
}

function labelOf(model: SheetModel, key: string): string {
  return model.byKey.get(key)?.label ?? key;
}

export const UNDO_BLOCKED_REASON = "Changed since this edit";

/** Undo's name: the one field it puts back, or how many. */
function undoLabel(model: SheetModel, changes: EditChange[]): string {
  const first = changes[0];
  if (changes.length === 1 && first !== undefined) return `Undo: put back ${labelOf(model, first.key)}`;
  return `Undo: put back ${changes.length} fields`;
}

function changeText(model: SheetModel, change: EditChange): string {
  const field = model.byKey.get(change.key);
  const { from, to } = change;
  const wasTyped = change.fromOrigin === "user";
  const { text, was } = typeof from === "number" && typeof to === "number" && !wasTyped
    ? formatNumberChange(lookOf(field), to, true, from)
    : { text: formatFieldValue(field, to, true), was: formatFieldValue(field, from, wasTyped) };
  return `${labelOf(model, change.key)} to ${text} (was ${was})`;
}

/** The pill note for a hand edit: what changed, from what, and Undo until it is undone. */
export function EditNote({ entry, model, canUndo, onUndo }: EditNoteProps) {
  const text = `You set ${entry.changes.map((change) => changeText(model, change)).join("; ")}`;
  const reasonId = useId();
  // Undo removes its own button, so the focus moves to "Undone" rather than falling back to the page.
  const isUndoPressed = useRef(false);
  const undone = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    if (entry.undone && isUndoPressed.current) undone.current?.focus();
  }, [entry.undone]);
  const undo = (): void => {
    isUndoPressed.current = true;
    onUndo();
  };
  return (
    <div className="edit-note">
      <span className="edit-note-pen" aria-hidden="true">
        ✎
      </span>
      <span>{text}</span>
      {entry.undone ? (
        <span ref={undone} className="edit-note-undone" tabIndex={-1}>Undone</span>
      ) : (
        <>
          <button
            type="button"
            aria-label={undoLabel(model, entry.changes)}
            aria-describedby={canUndo ? undefined : reasonId}
            title={canUndo ? undefined : UNDO_BLOCKED_REASON}
            disabled={!canUndo}
            onClick={undo}
          >
            Undo
          </button>
          {!canUndo && (
            <span id={reasonId} className="visually-hidden">
              {UNDO_BLOCKED_REASON}
            </span>
          )}
        </>
      )}
    </div>
  );
}
