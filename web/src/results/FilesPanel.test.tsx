import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { asRunDetail } from "../api/runDetailGuards";
import type { RunDetail } from "../api/types";
import { fakeFetch } from "../test/fakeFetch";
import { RUN_DETAIL, rawRunDetail } from "../test/fixtures";
import { ARCHIVE_LABEL, DOWNLOADING_TEXT, NO_FILES_TEXT } from "./download";
import { FilesPanel } from "./FilesPanel";
import { WithDownloads } from "../test/withDownloads";

const RUN = RUN_DETAIL.run_id;
const click = vi.fn();
let anchors: HTMLAnchorElement[] = [];

beforeEach(() => {
  click.mockClear();
  anchors = [];
  vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: () => "blob:fake", revokeObjectURL: vi.fn() }));
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
    anchors.push(this);
    click();
  });
});
afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks(); });

function bare(mutate: (raw: ReturnType<typeof rawRunDetail>) => void): RunDetail {
  const raw = rawRunDetail();
  mutate(raw);
  return asRunDetail(raw);
}

const body = (text = "x") => ({ response: () => new Response(text, { status: 200 }) });

test("lists every file with its size text, grouped run folder / kit / electrical", () => {
  render(<WithDownloads>{(downloads) => <FilesPanel detail={RUN_DETAIL} downloads={downloads} />}</WithDownloads>);
  expect(screen.getAllByRole("heading", { level: 3 }).map((h) => h.textContent))
    .toEqual(["Run folder", "Laser-cut kit", "Electrical"]);
  const row = screen.getByRole("button", { name: "Download oml.step" }).closest("li") as HTMLElement;
  expect(row.textContent).toBe("Download oml.step · 2.2 MB");
  const kit = screen.getByRole("heading", { name: "Laser-cut kit" }).parentElement as HTMLElement;
  expect(within(kit).getByRole("button", { name: "Download rib 1.dxf" })).toBeInTheDocument();
  expect(within(kit).getByText("· 8.9 kB")).toBeInTheDocument();
  expect(screen.getByText("· 2.2 MB")).toBeInTheDocument();
});

test("a file without size text is kept and shows no size", () => {
  const detail = bare((raw) => { raw.files[2]!.size_text = null; });
  render(<WithDownloads>{(downloads) => <FilesPanel detail={detail} downloads={downloads} />}</WithDownloads>);
  const row = screen.getByRole("button", { name: "Download oml.step" }).closest("li") as HTMLElement;
  expect(row.textContent).toBe("Download oml.step");
  expect(row.textContent).not.toMatch(/null/);
});

test("a failed download says which file and why, and the others still work", async () => {
  const user = userEvent.setup();
  fakeFetch({
    [`GET /api/runs/${RUN}/files/oml.step`]:
      { status: 404, json: { error: "not_found", message: "No such file in this run.", field_errors: [] } },
    [`GET /api/runs/${RUN}/files/design_report.md`]: body(),
  });
  render(<WithDownloads>{(downloads) => <FilesPanel detail={RUN_DETAIL} downloads={downloads} />}</WithDownloads>);
  await user.click(screen.getByRole("button", { name: "Download oml.step" }));
  expect(await screen.findByText("Could not download oml.step: No such file in this run.", { selector: ".download-failed" })).toBeInTheDocument();
  expect(screen.getByRole("status")).toHaveTextContent(/^Could not download oml\.step: No such file in this run\.$/);
  expect(click).not.toHaveBeenCalled();
  await user.click(screen.getByRole("button", { name: "Download design_report.md" }));
  await waitFor(() => expect(click).toHaveBeenCalledTimes(1));
});

test("Download all fetches the archive and saves it as <run id>.zip", async () => {
  const user = userEvent.setup();
  const { calls } = fakeFetch({ [`GET /api/runs/${RUN}/archive`]: body() });
  render(<WithDownloads>{(downloads) => <FilesPanel detail={RUN_DETAIL} downloads={downloads} />}</WithDownloads>);
  await user.click(screen.getByRole("button", { name: ARCHIVE_LABEL }));
  await waitFor(() => expect(click).toHaveBeenCalledTimes(1));
  expect(calls).toHaveLength(1);
  expect(anchors[0]?.download).toBe(`${RUN}.zip`);
});

test("an archive 413 is said in words", async () => {
  const user = userEvent.setup();
  fakeFetch({ [`GET /api/runs/${RUN}/archive`]:
    { status: 413, json: { error: "too_large", message: "The archive is too large.", field_errors: [] } } });
  render(<WithDownloads>{(downloads) => <FilesPanel detail={RUN_DETAIL} downloads={downloads} />}</WithDownloads>);
  await user.click(screen.getByRole("button", { name: ARCHIVE_LABEL }));
  expect(await screen.findByText("Could not download 20261219T101500Z-g1-demo.zip: The archive is too large.", { selector: ".download-failed" })).toBeInTheDocument();
  expect(click).not.toHaveBeenCalled();
});

test("a second click while downloading is ignored and the button is disabled", async () => {
  const user = userEvent.setup();
  let release: (r: Response) => void = () => undefined;
  const pending = new Promise<Response>((resolve) => { release = resolve; });
  const stub = vi.fn(() => pending);
  vi.stubGlobal("fetch", stub);
  render(<WithDownloads>{(downloads) => <FilesPanel detail={RUN_DETAIL} downloads={downloads} />}</WithDownloads>);
  const button = screen.getByRole("button", { name: "Download oml.step" });
  await user.click(button);
  expect(screen.getAllByText(DOWNLOADING_TEXT).length).toBeGreaterThan(0);
  expect(button).toHaveAttribute("aria-disabled", "true");
  expect(button).not.toBeDisabled();
  expect(button).toHaveFocus();
  expect(button).toHaveAccessibleDescription(DOWNLOADING_TEXT);
  await user.click(button);
  expect(stub).toHaveBeenCalledTimes(1);
  release(new Response("x", { status: 200 }));
  await waitFor(() => expect(click).toHaveBeenCalledTimes(1));
  await waitFor(() => expect(button).not.toHaveAttribute("aria-disabled"));
});

test("leaving the panel aborts a download in flight", () => {
  let signal: AbortSignal | null | undefined;
  vi.stubGlobal("fetch", vi.fn((_u: string, init: RequestInit) => { signal = init.signal; return new Promise(() => undefined); }));
  const { unmount } = render(<WithDownloads>{(downloads) => <FilesPanel detail={RUN_DETAIL} downloads={downloads} />}</WithDownloads>);
  screen.getByRole("button", { name: "Download oml.step" }).click();
  unmount();
  expect(signal?.aborted).toBe(true);
});

test("no archive button while the run is active", () => {
  const detail = bare((raw) => { raw.archive_url = null; });
  render(<WithDownloads>{(downloads) => <FilesPanel detail={detail} downloads={downloads} />}</WithDownloads>);
  expect(screen.queryByRole("button", { name: ARCHIVE_LABEL })).toBeNull();
});

test("no files and no archive says so", () => {
  const detail = bare((raw) => { raw.files = []; raw.archive_url = null; });
  render(<WithDownloads>{(downloads) => <FilesPanel detail={detail} downloads={downloads} />}</WithDownloads>);
  expect(screen.getByText(NO_FILES_TEXT)).toBeInTheDocument();
});
