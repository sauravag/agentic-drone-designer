/**
 * The run's own design chat in the results dock: the airframe opening while nothing is asked yet, the saved
 * messages, and a capped box. With no LLM, or on a run that cannot chat, the box is off and says why (spec
 * decision 6). New messages are read once through the log; a failed send is spoken once in the box's own status.
 */
import { useId, useRef, useState } from "react";
import type { FormEvent } from "react";

import type { ChatInfo, ChatEntry, ChatOpening, Meta } from "../api/types";
import { enterToSend } from "../composer/enterToSend";
import { charCount, clipToChars } from "../format/text";
import { CHAT_BOX_LABEL, CHAT_HEADING, CHAT_PLACEHOLDER, CHAT_SENDING, noLlmText } from "./chatCopy";
import { ChatEntryView } from "./ChatEntryView";
import { useRunChat } from "./useRunChat";
import "./Chat.css";

export interface RunChatProps {
  runId: string;
  initial: ChatEntry[];
  info: ChatInfo;
  llm: Meta["llm"];
  maxChars: number;
}

function OpeningView({ opening }: { opening: ChatOpening }) {
  return (
    <div className="chat-opening">
      <p>{opening.heading}</p>
      {opening.gates.length > 0 && (
        <ul>{opening.gates.map((gate, i) => <li key={i}>{`${gate.name}: ${gate.detail}`}</li>)}</ul>
      )}
      <p>{opening.knobs}</p>
    </div>
  );
}

/** Why the box is off, or null when it is on. */
function closedNote(info: ChatInfo, llm: Meta["llm"]): string | null {
  return llm.available ? info.closed_reason : noLlmText();
}

export function RunChat({ runId, initial, info, llm, maxChars }: RunChatProps) {
  const chat = useRunChat(runId, initial);
  const [text, setText] = useState("");
  const box = useRef<HTMLTextAreaElement>(null);
  const headingId = useId();
  const boxId = useId();
  const noteId = useId();
  const note = closedNote(info, llm);
  const trimmed = text.trim();
  const canSubmit = note === null && !chat.sending && trimmed.length > 0;

  async function submit(): Promise<void> {
    if (!canSubmit) return;
    if (await chat.send(trimmed)) setText("");
    // Send is off while the question is in flight, so a pressed Send loses focus: the box takes it back, unless the
    // user has moved on to something else meanwhile.
    if (document.activeElement === null || document.activeElement === document.body) box.current?.focus();
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>): void {
    event.preventDefault();
    void submit();
  }

  return (
    <section className="chat" aria-labelledby={headingId}>
      <h3 id={headingId} className="chat-heading">{CHAT_HEADING}</h3>
      {chat.entries.length === 0 && info.opening !== null && <OpeningView opening={info.opening} />}
      <ol className="chat-log" role="log" aria-live="polite" aria-labelledby={headingId}>
        {chat.entries.map((entry, i) => <li key={i}><ChatEntryView entry={entry} /></li>)}
      </ol>
      {chat.warning !== null && <p className="chat-warning">{chat.warning}</p>}
      {chat.sending && <p className="chat-sending" aria-busy="true">{CHAT_SENDING}</p>}
      <form className="chat-composer" onSubmit={handleSubmit}>
        <label className="visually-hidden" htmlFor={boxId}>{CHAT_BOX_LABEL}</label>
        <textarea
          ref={box}
          id={boxId}
          className="chat-box"
          rows={2}
          value={text}
          placeholder={CHAT_PLACEHOLDER}
          disabled={note !== null}
          aria-describedby={note === null ? undefined : noteId}
          // The cap is enforced here in code points; a `maxLength` attribute would count UTF-16 units instead.
          onChange={(event) => setText(clipToChars(event.target.value, maxChars))}
          onKeyDown={(event) => enterToSend(event, () => void submit())}
        />
        <div className="chat-bar">
          <span className="chat-count mono">{`${charCount(text)} / ${maxChars}`}</span>
          <button type="submit" className="chat-send" disabled={!canSubmit}>Send</button>
        </div>
        {note !== null && <p id={noteId} className="chat-note">{note}</p>}
        <p className="chat-error" role="status">{chat.error ?? ""}</p>
      </form>
    </section>
  );
}
