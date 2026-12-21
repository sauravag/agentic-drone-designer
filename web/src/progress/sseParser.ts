/**
 * A server-sent-events parser for a fetch response body, following the WHATWG field rules:
 * - lines end in CRLF, LF or CR (a CR at the end of one chunk and an LF at the start of the next count once);
 * - a line starting with `:` is a comment (the server's `: keep-alive` heartbeat);
 * - `data` lines join with "\n"; one space after the colon is stripped; `event` defaults to "message";
 * - a block with no `data` line is not dispatched;
 * - an event still open when the stream ends (no closing blank line) is dropped, as the spec says.
 *
 * `id` belongs to its own block only: unlike the spec's last-event-id, a clock block never inherits the id of the
 * event before it (decision 2).
 */
import type { SseMessage } from "../api/types";

export interface SseParser {
  /** Feeds decoded text (any chunk boundary) and returns the messages it completed. */
  push(text: string): SseMessage[];
}

interface Block {
  event: string;
  id: string | null;
  data: string[];
}

const DEFAULT_EVENT = "message";
const BOM = "\uFEFF";

function emptyBlock(): Block {
  return { event: DEFAULT_EVENT, id: null, data: [] };
}

function applyField(block: Block, line: string): Block {
  const colon = line.indexOf(":");
  const name = colon === -1 ? line : line.slice(0, colon);
  const raw = colon === -1 ? "" : line.slice(colon + 1);
  const value = raw.startsWith(" ") ? raw.slice(1) : raw;
  switch (name) {
    case "event":
      return { ...block, event: value === "" ? DEFAULT_EVENT : value };
    case "id":
      return value.includes("\u0000") ? block : { ...block, id: value };
    case "data":
      return { ...block, data: [...block.data, value] };
    default:
      return block; // retry and unknown fields carry nothing the client uses
  }
}

export function createSseParser(): SseParser {
  let line = "";
  let block = emptyBlock();
  let skipLf = false;
  let isFirstChunk = true;

  // No cap on a line's length: the server frames and caps its own output.
  function endLine(out: SseMessage[]): void {
    if (line === "") {
      if (block.data.length > 0) {
        out.push({ id: block.id, event: block.event, data: block.data.join("\n") });
      }
      block = emptyBlock();
    } else if (!line.startsWith(":")) {
      block = applyField(block, line);
    }
    line = "";
  }

  return {
    push(text) {
      const out: SseMessage[] = [];
      const input = isFirstChunk && text.startsWith(BOM) ? text.slice(1) : text;
      if (text !== "") isFirstChunk = false;
      for (const ch of input) {
        if (skipLf) {
          skipLf = false;
          if (ch === "\n") continue;
        }
        if (ch === "\r" || ch === "\n") {
          endLine(out);
          skipLf = ch === "\r";
        } else {
          line += ch;
        }
      }
      return out;
    },
  };
}

/**
 * Reads a fetch body to its end, decoding UTF-8 in stream mode so a character split across chunks survives.
 * `onBytes` fires for every chunk (heartbeats too), so a caller can tell a quiet connection from a dead one.
 * Resolves when the stream ends or `signal` aborts (no message is delivered after the abort); rejects when a read
 * or `onMessage` throws. The body is cancelled and its lock released on every way out but a normal end.
 */
export async function readEventStream(
  body: ReadableStream<Uint8Array>,
  onMessage: (message: SseMessage) => void,
  onBytes: () => void,
  signal?: AbortSignal,
): Promise<void> {
  const reader = body.getReader();
  const decoder = new TextDecoder("utf-8");
  const parser = createSseParser();
  const cancel = (): void => void reader.cancel().catch(() => undefined);
  signal?.addEventListener("abort", cancel);
  try {
    for (;;) {
      if (signal?.aborted) return cancel();
      const { done, value } = await reader.read();
      if (done || signal?.aborted) return;
      onBytes();
      for (const message of parser.push(decoder.decode(value, { stream: true }))) {
        if (signal?.aborted) return cancel();
        onMessage(message);
      }
    }
  } catch (error) {
    cancel();
    throw error;
  } finally {
    signal?.removeEventListener("abort", cancel);
    reader.releaseLock();
  }
}
