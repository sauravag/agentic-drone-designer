import { useEffect, useRef, type ReactNode } from "react";

import type { ThreadEntry } from "../mission/missionState";
import type { SheetModel } from "../sheet/sheetModel";
import { EditNote } from "./EditNote";
import "./Thread.css";
import { UnderstoodCard } from "./UnderstoodCard";

export interface ThreadProps {
  entries: ThreadEntry[];
  model: SheetModel;
  canUndo: (entryId: number) => boolean;
  onUndo: (entryId: number) => void;
  /** Why every Undo is off right now (the run moment's lock), or null when only a later edit can block one. */
  blockedReason?: string | null;
  /** Shown under the welcome line (the reference gallery). */
  welcome: ReactNode;
  /** False once a run has ended: the docked thread is the conversation only, without the welcome and gallery. */
  showWelcome?: boolean;
}

export const WELCOME_TEXT =
  "Three ways to start: describe the mission below, pick a reference design, or fill in the mission sheet on the right. They stay in sync, so mix them freely.";

/** An agent message: the avatar, then its content. The run's design chat shows its answers the same way. */
export function AgentLine({ children }: { children: ReactNode }) {
  return (
    <div className="thread-agent">
      <span className="thread-avatar" aria-hidden="true" />
      <div className="thread-agent-body">{children}</div>
    </div>
  );
}

interface EntryProps {
  entry: ThreadEntry;
  model: SheetModel;
  canUndo: (entryId: number) => boolean;
  onUndo: (entryId: number) => void;
  blockedReason: string | null;
}

function Entry({ entry, model, canUndo, onUndo, blockedReason }: EntryProps) {
  switch (entry.kind) {
    case "user":
      return <p className="thread-user">{entry.text}</p>;
    case "agent":
      return (
        <AgentLine>
          <p>{entry.text}</p>
        </AgentLine>
      );
    case "understood":
      return (
        <AgentLine>
          <UnderstoodCard chips={entry.chips} notes={entry.notes} />
        </AgentLine>
      );
    case "edit":
      return <EditNote entry={entry} model={model} canUndo={canUndo(entry.id)} onUndo={() => onUndo(entry.id)}
        blockedReason={blockedReason ?? undefined} />;
    case "reference":
      return <p className="thread-status">{`Started from ${entry.name}. Every field now holds its values.`}</p>;
    case "defaults":
      return <p className="thread-status">Started from the defaults.</p>;
    case "error":
      return (
        <div className="thread-error">
          <p>{entry.message}</p>
          {entry.details.length > 0 && (
            <ul>
              {entry.details.map((detail, index) => (
                <li key={index}>{detail}</li>
              ))}
            </ul>
          )}
        </div>
      );
  }
}

/** The conversation: the welcome and gallery first (unless hidden), then every thread entry as plain text. */
export function Thread({ entries, model, canUndo, onUndo, blockedReason = null, welcome, showWelcome = true }: ThreadProps) {
  const end = useRef<HTMLDivElement>(null);
  const shownCount = useRef(entries.length);

  // A new entry brings the newest one into view; the first render and a cleared thread don't scroll.
  // jsdom and old browsers may lack scrollIntoView, hence the optional call.
  useEffect(() => {
    const grew = entries.length > shownCount.current;
    shownCount.current = entries.length;
    if (grew) end.current?.scrollIntoView?.({ block: "end" });
  }, [entries.length]);

  return (
    <div className="thread" role="log" aria-label="Conversation" aria-live="polite">
      {showWelcome && (
        <AgentLine>
          <p>{WELCOME_TEXT}</p>
          {welcome}
        </AgentLine>
      )}
      {entries.map((entry) => (
        <Entry key={entry.id} entry={entry} model={model} canUndo={canUndo} onUndo={onUndo} blockedReason={blockedReason} />
      ))}
      <div ref={end} className="thread-end" aria-hidden="true" />
    </div>
  );
}
