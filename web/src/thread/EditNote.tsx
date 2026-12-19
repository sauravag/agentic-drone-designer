import { useId } from "react";

import { formatFieldValue } from "../format/number";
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
  const to = formatFieldValue(field, change.to);
  const from = formatFieldValue(field, change.from);
  return `${labelOf(model, change.key)} to ${to} (was ${from})`;
}

/** The pill note for a hand edit: what changed, from what, and Undo until it is undone. */
export function EditNote({ entry, model, canUndo, onUndo }: EditNoteProps) {
  const text = `You set ${entry.changes.map((change) => changeText(model, change)).join("; ")}`;
  const reasonId = useId();
  return (
    <div className="edit-note">
      <span className="edit-note-pen" aria-hidden="true">
        ✎
      </span>
      <span>{text}</span>
      {entry.undone ? (
        <span className="edit-note-undone">Undone</span>
      ) : (
        <>
          <button
            type="button"
            aria-label={undoLabel(model, entry.changes)}
            aria-describedby={canUndo ? undefined : reasonId}
            title={canUndo ? undefined : UNDO_BLOCKED_REASON}
            disabled={!canUndo}
            onClick={onUndo}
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
