import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { NETWORK_ERROR_MESSAGE } from "../api/client";
import { fakeFetch } from "../test/fakeFetch";
import { downloadFile } from "./download";

const createObjectURL = vi.fn(() => "blob:fake");
const revokeObjectURL = vi.fn();
let anchors: HTMLAnchorElement[];

beforeEach(() => {
  anchors = [];
  createObjectURL.mockClear();
  revokeObjectURL.mockClear();
  vi.stubGlobal("URL", Object.assign(URL, { createObjectURL, revokeObjectURL }));
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
    anchors.push(this);
  });
});
afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks(); });

const ok = (headers: Record<string, string> = {}) => ({
  response: () => new Response("data", { status: 200, headers }),
});

test("downloads the body under the file's name and revokes the object URL", async () => {
  const { calls } = fakeFetch({ "GET /x": ok() });
  await downloadFile("/x", "x.step");
  expect(calls[0]?.init).toMatchObject({ credentials: "same-origin", cache: "no-store" });
  expect(anchors).toHaveLength(1);
  expect(anchors[0]?.download).toBe("x.step");
  expect(anchors[0]?.href).toBe("blob:fake");
  await vi.waitFor(() => { expect(revokeObjectURL).toHaveBeenCalledWith("blob:fake"); });
});

test("always saves under the caller's name, whatever the server suggests", async () => {
  fakeFetch({ "GET /x": ok({ "Content-Disposition": 'attachment; filename="../evil.zip"' }) });
  await downloadFile("/x", "fallback.zip");
  expect(anchors[0]?.download).toBe("fallback.zip");
});

test("revokes the object URL after the click, on the next tick", async () => {
  fakeFetch({ "GET /x": ok() });
  await downloadFile("/x", "x");
  expect(revokeObjectURL).not.toHaveBeenCalled();
  await vi.waitFor(() => { expect(revokeObjectURL).toHaveBeenCalledWith("blob:fake"); });
});

test.each([
  [404, "not_found", "No such file in this run."],
  [409, "busy", "The run is still active."],
  [413, "too_large", "The archive is too large."],
])("a %i rejects with the server's message and saves nothing", async (status, error, message) => {
  fakeFetch({ "GET /x": { status, json: { error, message, field_errors: [] } } });
  await expect(downloadFile("/x", "x")).rejects.toMatchObject({ message, status });
  expect(anchors).toHaveLength(0);
  expect(createObjectURL).not.toHaveBeenCalled();
});

test("a network failure rejects with the network message", async () => {
  fakeFetch({});
  await expect(downloadFile("/x", "x")).rejects.toMatchObject({ message: NETWORK_ERROR_MESSAGE });
});

test("an abort rejects as an abort", async () => {
  fakeFetch({ "GET /x": ok() });
  const controller = new AbortController();
  vi.stubGlobal("fetch", vi.fn(() => Promise.reject(new DOMException("x", "AbortError"))));
  controller.abort();
  await expect(downloadFile("/x", "x", controller.signal)).rejects.toMatchObject({ name: "AbortError" });
});

test("revokes the URL even when the click throws", async () => {
  fakeFetch({ "GET /x": ok() });
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => { throw new Error("boom"); });
  await expect(downloadFile("/x", "x")).rejects.toThrow("boom");
  await vi.waitFor(() => { expect(revokeObjectURL).toHaveBeenCalledWith("blob:fake"); });
});
