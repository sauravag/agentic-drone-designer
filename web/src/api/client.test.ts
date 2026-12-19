import { afterEach, describe, expect, test, vi } from "vitest";

import { fakeFetch } from "../test/fakeFetch";
import { META_HOST } from "../test/fixtures";
import {
  ApiRequestError,
  BAD_RESPONSE_MESSAGE,
  getJson,
  NETWORK_ERROR_MESSAGE,
  postJson,
  readableFailure,
  readableMessage,
  SERVER_FAULT_MESSAGE,
} from "./client";
import { asMeta, asRunStart } from "./guards";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("getJson and postJson", () => {
  test("returns the guarded body on 200 and 202", async () => {
    fakeFetch({
      "GET /api/meta": { status: 200, json: META_HOST },
      "POST /api/runs": { status: 202, json: { job_id: "j1", clarification: null } },
    });

    await expect(getJson("/api/meta", asMeta)).resolves.toEqual(META_HOST);
    await expect(postJson("/api/runs", { depth: "quick" }, asRunStart)).resolves.toEqual({
      job_id: "j1",
      clarification: null,
    });
  });

  test("turns the error envelope into ApiRequestError with field errors", async () => {
    fakeFetch({
      "POST /api/runs": {
        status: 422,
        json: {
          error: "invalid",
          message: "The mission sheet has invalid values.",
          field_errors: ["Endurance (h): Input should be greater than or equal to 0.2"],
        },
      },
    });

    await expect(postJson("/api/runs", {}, asRunStart)).rejects.toMatchObject({
      status: 422,
      code: "invalid",
      message: "The mission sheet has invalid values.",
      fieldErrors: ["Endurance (h): Input should be greater than or equal to 0.2"],
    });
  });

  test("a 409 not_started and a 403 from the same-origin guard keep the server's words", async () => {
    fakeFetch({
      "POST /api/parse": { status: 409, json: { error: "not_started", message: "No LLM key is set.", field_errors: [] } },
      "POST /api/runs": { status: 403, json: { error: "forbidden", message: "Cross-site request refused.", field_errors: [] } },
    });

    await expect(postJson("/api/parse", { text: "x" }, asRunStart)).rejects.toMatchObject({
      status: 409,
      code: "not_started",
      message: "No LLM key is set.",
      fieldErrors: [],
    });
    await expect(postJson("/api/runs", {}, asRunStart)).rejects.toMatchObject({ status: 403, code: "forbidden" });
  });

  test("a non-JSON error body becomes a generic message", async () => {
    fakeFetch({ "GET /api/meta": { status: 500, text: "<h1>oops</h1>" } });

    const error = await getJson("/api/meta", asMeta).catch((e: unknown) => e);

    expect(error).toBeInstanceOf(ApiRequestError);
    expect(error).toMatchObject({ status: 500, code: "http", message: SERVER_FAULT_MESSAGE, fieldErrors: [] });
  });

  test("a JSON error body that is not the envelope becomes a generic message", async () => {
    fakeFetch({ "GET /api/meta": { status: 502, json: { detail: "bad gateway" } } });

    await expect(getJson("/api/meta", asMeta)).rejects.toMatchObject({
      status: 502,
      code: "http",
      message: SERVER_FAULT_MESSAGE,
    });
  });

  test("a 4xx without the envelope names the status", async () => {
    fakeFetch({ "GET /api/meta": { status: 404, text: "Not Found" } });

    await expect(getJson("/api/meta", asMeta)).rejects.toMatchObject({
      status: 404,
      code: "http",
      message: "The server answered 404.",
    });
  });

  test("a network failure says how to start the server", async () => {
    fakeFetch({});

    await expect(getJson("/api/meta", asMeta)).rejects.toMatchObject({
      status: 0,
      code: "network",
      message: NETWORK_ERROR_MESSAGE,
    });
  });

  test("an aborted request is rethrown as is", async () => {
    const abort = new DOMException("The operation was aborted.", "AbortError");
    vi.stubGlobal("fetch", vi.fn(() => Promise.reject(abort)));

    await expect(getJson("/api/meta", asMeta, new AbortController().signal)).rejects.toBe(abort);
  });

  test("posts JSON with same-origin credentials", async () => {
    const payload = { requirements: { mission_name: "Coast" }, depth: "quick" };
    const { calls } = fakeFetch({ "POST /api/runs": { status: 202, json: { job_id: "j1", clarification: null } } });

    await postJson("/api/runs", payload, asRunStart);

    expect(calls).toHaveLength(1);
    const init = calls[0]!.init;
    expect(init.method).toBe("POST");
    expect(init.credentials).toBe("same-origin");
    expect(new Headers(init.headers).get("Content-Type")).toBe("application/json");
    expect(new Headers(init.headers).get("Accept")).toBe("application/json");
    expect(init.body).toBe(JSON.stringify(payload));
    expect(calls[0]!.body).toEqual(payload);
  });

  test("gets with same-origin credentials, an Accept header and the caller's signal", async () => {
    const { calls } = fakeFetch({ "GET /api/meta": { status: 200, json: META_HOST } });
    const signal = new AbortController().signal;

    await getJson("/api/meta", asMeta, signal);

    const init = calls[0]!.init;
    expect(init.method).toBe("GET");
    expect(init.credentials).toBe("same-origin");
    expect(init.signal).toBe(signal);
    expect(new Headers(init.headers).get("Accept")).toBe("application/json");
    expect(new Headers(init.headers).has("Content-Type")).toBe(false);
  });

  test("an unreadable success body is a bad_response error", async () => {
    fakeFetch({ "GET /api/meta": { status: 200, json: { nope: 1 } } });

    await expect(getJson("/api/meta", asMeta)).rejects.toMatchObject({
      status: 0,
      code: "bad_response",
      message: BAD_RESPONSE_MESSAGE,
    });
  });

  test("a success body that is not JSON is a bad_response error", async () => {
    fakeFetch({ "GET /api/meta": { status: 200, text: "<html></html>" } });

    await expect(getJson("/api/meta", asMeta)).rejects.toMatchObject({ code: "bad_response" });
  });
});

describe("readableMessage", () => {
  test("an API error keeps its own message", () => {
    expect(readableMessage(new ApiRequestError(0, "network", NETWORK_ERROR_MESSAGE))).toBe(NETWORK_ERROR_MESSAGE);
  });

  test("anything else reads as the bad-response sentence and is logged for whoever debugs", () => {
    const log = vi.spyOn(console, "error").mockImplementation(() => undefined);
    const bug = new TypeError("x is undefined");

    expect(readableMessage(bug)).toBe(BAD_RESPONSE_MESSAGE);
    expect(log).toHaveBeenCalledWith("Unexpected failure talking to the API:", bug);
    log.mockRestore();
  });
});

describe("readableFailure", () => {
  test("an API error keeps its message and its field errors", () => {
    const error = new ApiRequestError(422, "invalid_requirements", "Some values are not accepted.", ["a: too big"]);
    expect(readableFailure(error)).toEqual({ message: "Some values are not accepted.", details: ["a: too big"] });
  });

  test("anything else is the bad-response sentence with no details, logged", () => {
    const log = vi.spyOn(console, "error").mockImplementation(() => undefined);
    const bug = new TypeError("boom");

    expect(readableFailure(bug)).toEqual({ message: BAD_RESPONSE_MESSAGE, details: [] });
    expect(log).toHaveBeenCalledWith("Unexpected failure talking to the API:", bug);
    log.mockRestore();
  });
});
