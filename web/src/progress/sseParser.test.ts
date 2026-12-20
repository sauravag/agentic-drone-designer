import { afterEach, describe, expect, test, vi } from "vitest";

import { RAW_JOB_EVENTS, sseBody } from "../test/fixtures";
import { ControlledSse } from "../test/fakeStream";
import { fakeFetch } from "../test/fakeFetch";
import type { SseMessage } from "../api/types";
import { createSseParser, readEventStream } from "./sseParser";

afterEach(() => vi.unstubAllGlobals());

const BYTES = new TextEncoder();

describe("createSseParser", () => {
  test("splits blocks across arbitrary chunk boundaries", () => {
    const parser = createSseParser();
    const text = sseBody(RAW_JOB_EVENTS.slice(0, 3));
    const got = [...text].flatMap((ch) => parser.push(ch));
    expect(got.map((m) => [m.id, m.event])).toEqual([["0", "queued"], ["1", "started"], ["2", RAW_JOB_EVENTS[2]!.kind]]);
  });

  test("a CRLF split across two chunks ends one line", () => {
    const parser = createSseParser();
    const got = [...parser.push("id: 1\r"), ...parser.push("\nevent: step\r\ndata: x\r"), ...parser.push("\n\r"), ...parser.push("\n")];
    expect(got).toEqual([{ id: "1", event: "step", data: "x" }]);
  });

  test("a bare CR ends a line", () => {
    expect(createSseParser().push("event: a\rdata: b\r\r")).toEqual([{ id: null, event: "a", data: "b" }]);
  });

  test("comments are skipped and a clock keeps no id from the event before it", () => {
    const got = createSseParser().push('id: 4\nevent: step\ndata: {}\n\n: keep-alive\n\nevent: clock\ndata: {"elapsed_s": 1}\n\n');
    expect(got.map((m) => m.id)).toEqual(["4", null]);
  });

  test("multi-line data joins with a newline", () => {
    expect(createSseParser().push("data: a\ndata:b\ndata\n\n")).toEqual([{ id: null, event: "message", data: "a\nb\n" }]);
  });

  test("strips only one leading space after the colon", () => {
    expect(createSseParser().push("data:  two\n\n")[0]!.data).toBe(" two");
  });

  test("a block with no data is not dispatched", () => {
    expect(createSseParser().push("event: step\nid: 3\n\n")).toEqual([]);
  });

  test("a final event with no blank line is never dispatched", () => {
    expect(createSseParser().push("id: 1\nevent: step\ndata: x\n")).toEqual([]);
  });
});

async function collect(sse: ControlledSse, drive: () => void) {
  const messages: SseMessage[] = [];
  let bytes = 0;
  const done = readEventStream(sse.response().body!, (m) => messages.push(m), () => (bytes += 1));
  drive();
  await done;
  return { messages, bytes };
}

describe("readEventStream", () => {
  test("decodes a multi-byte character split across chunks", async () => {
    const sse = new ControlledSse();
    const all = BYTES.encode("id: 1\nevent: log\ndata: café\n\n");
    const cut = all.indexOf(0xc3) + 1;
    const { messages } = await collect(sse, () => {
      sse.push(all.slice(0, cut));
      sse.push(all.slice(cut));
      sse.close();
    });
    expect(messages).toEqual([{ id: "1", event: "log", data: "café" }]);
  });

  test("reports bytes for heartbeats and resolves at the end", async () => {
    const sse = new ControlledSse();
    const { messages, bytes } = await collect(sse, () => {
      sse.push(": keep-alive\n\n");
      sse.push(": keep-alive\n\n");
      sse.close();
    });
    expect([messages, bytes]).toEqual([[], 2]);
  });

  test("rejects when the read fails", async () => {
    const sse = new ControlledSse();
    const done = readEventStream(sse.response().body!, () => undefined, () => undefined);
    sse.fail();
    await expect(done).rejects.toThrow("network");
  });
});

describe("ControlledSse", () => {
  test("is a text/event-stream response with the given status", () => {
    const res = new ControlledSse().response(503);
    expect([res.status, res.headers.get("Content-Type")]).toEqual([503, "text/event-stream"]);
  });

  test("push, close and fail do nothing once the reader cancelled", async () => {
    const sse = new ControlledSse();
    const reader = sse.response().body!.getReader();
    expect(sse.cancelled).toBe(false);
    await reader.cancel();
    expect(sse.cancelled).toBe(true);
    expect(() => {
      sse.push("data: x\n\n");
      sse.close();
      sse.fail();
    }).not.toThrow();
  });
});

describe("fakeFetch stream routes", () => {
  test("an sse route answers with an event-stream body", async () => {
    fakeFetch({ "GET /s": { status: 200, sse: sseBody(RAW_JOB_EVENTS.slice(0, 1)) } });
    const res = await fetch("/s");
    const messages: SseMessage[] = [];
    await readEventStream(res.body!, (m) => messages.push(m), () => undefined);
    expect(res.headers.get("Content-Type")).toBe("text/event-stream");
    expect(messages.map((m) => m.event)).toEqual(["queued"]);
  });

  test("a response route returns the response it builds", async () => {
    const sse = new ControlledSse();
    fakeFetch({ "GET /s": { response: () => sse.response() } });
    expect((await fetch("/s")).status).toBe(200);
  });
});
