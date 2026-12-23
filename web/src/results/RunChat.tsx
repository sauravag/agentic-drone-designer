/**
 * The run's own design chat in the results dock: the airframe opening while nothing is asked yet, the saved
 * messages, and a capped box. With no LLM, or on a run that cannot chat, the box is off and says why (spec
 * decision 6). New messages are read once through the log; a failed send is spoken once in the box's own status.
 */
import { useEffect, useId, useRef, useState } from "react";
import type { FormEvent } from "react";

import type { ChatInfo, ChatEntry, ChatOpening, Meta } from "../api/types";
import { enterToSend } from "../composer/enterToSend";
import { capCountText, isAtCap as reachesCap } from "../composer/textCap";
import { clipToChars } from "../format/text";
import { CHAT_BOX_LABEL, CHAT_HEADING, CHAT_PLACEHOLDER, CHAT_SENDING, chatCapText, noLlmText } from "./chatCopy";
import { AGENT_ROLE, ChatEntryView } from "./ChatEntryView";
import { type FollowUpActions, FollowUps } from "./FollowUps";
import { useRunChat } from "./useRunChat";
import "./Chat.css";

export interface RunChatProps {
  runId: string;
  initial: ChatEntry[];
  info: ChatInfo;
  llm: Meta["llm"];
  maxChars: number;
  /** The question left unsent when this chat was last on screen, and where to keep it when it goes. */
  unsent?: UnsentQuestion;
  /** The run's follow-up chips and what they and the proposals can open. */
  followUps?: FollowUpActions;
}

export interface UnsentQuestion {
  textFor: (runId: string) => string;
  keep: (runId: string, text: string) => void;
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

/** Each entry's answer number: 1 for the first agent entry, 2 for the next; designer entries carry the last one. */
function answerNumbers(entries: ChatEntry[]): number[] {
  return entries.reduce<number[]>((numbers, entry) => {
    const last = numbers[numbers.length - 1] ?? 0;
    return [...numbers, entry.role === AGENT_ROLE ? last + 1 : last];
  }, []);
}

/** Why the box is off, or null when it is on. */
function closedNote(info: ChatInfo, llm: Meta["llm"]): string | null {
  return llm.available ? info.closed_reason : noLlmText();
}

export function RunChat({ runId, initial, info, llm, maxChars, unsent, followUps }: RunChatProps) {
  const chat = useRunChat(runId, initial);
  const [text, setText] = useState(() => unsent?.textFor(runId) ?? "");
  useEffect(() => { unsent?.keep(runId, text); }, [unsent, runId, text]);
  const box = useRef<HTMLTextAreaElement>(null);
  const headingId = useId();
  const boxId = useId();
  const noteId = useId();
  const countId = useId();
  const sendingId = useId();
  const note = closedNote(info, llm);
  const trimmed = text.trim();
  const canSubmit = note === null && !chat.sending && trimmed.length > 0;
  const isAtCap = reachesCap(text, maxChars);
  // The one status region: a failed send first, then reaching the cap, then the last answer's warning (not saved).
  // Each is said once, when it appears.
  const spoken = chat.error ?? (isAtCap ? chatCapText(maxChars) : chat.warning) ?? "";
  const numbers = answerNumbers(chat.entries);

  async function submit(): Promise<void> {
    if (!canSubmit) return;
    const sent = text;
    // Text typed while the question was answered is the next question: keep it.
    if (await chat.send(trimmed)) setText((current) => (current === sent ? "" : current));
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
      <div className="chat-log" role="log" aria-live="polite" aria-labelledby={headingId}>
        <ol>
          {/* Keyed by position: the server only appends to a chat, so an index always names the same message. */}
          {chat.entries.map((entry, i) => (
            <li key={i}><ChatEntryView entry={entry} answerNumber={numbers[i] ?? 0}
              rerun={followUps?.rerun} /></li>
          ))}
        </ol>
      </div>
      {chat.sending && <p id={sendingId} className="chat-sending" aria-busy="true">{CHAT_SENDING}</p>}
      {/* A chip's question goes by itself: the text typed in the box is the user's next one, and stays. */}
      {followUps !== undefined && (
        <FollowUps {...followUps} closedId={note === null ? null : noteId} onAsk={(message) => void chat.send(message)}
          chatOffId={note !== null ? noteId : chat.sending ? sendingId : null} />
      )}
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
          aria-describedby={note === null ? countId : `${countId} ${noteId}`}
          // The cap is enforced here in code points; a `maxLength` attribute would count UTF-16 units instead.
          onChange={(event) => setText(clipToChars(event.target.value, maxChars))}
          onKeyDown={(event) => enterToSend(event, () => void submit())}
        />
        <div className="chat-bar">
          <span id={countId} className="chat-count mono">{capCountText(text, maxChars)}</span>
          <button type="submit" className="chat-send" disabled={!canSubmit}>Send</button>
        </div>
        {note !== null && <p id={noteId} className="chat-note">{note}</p>}
        <p className={chat.error === null ? "chat-status" : "chat-status chat-error"} role="status">{spoken}</p>
      </form>
    </section>
  );
}
