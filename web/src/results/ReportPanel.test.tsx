import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { asRunDetail } from "../api/runDetailGuards";
import { fakeFetch } from "../test/fakeFetch";
import { RUN_DETAIL, rawRunDetail } from "../test/fixtures";
import { NO_REPORT_TEXT } from "./download";
import { ReportPanel } from "./ReportPanel";
import { WithDownloads } from "../test/withDownloads";

const click = vi.fn();
beforeEach(() => {
  click.mockClear();
  vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: () => "blob:fake", revokeObjectURL: vi.fn() }));
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(click);
});
afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks(); });

test("shows the report and offers its markdown and PDF files", async () => {
  const user = userEvent.setup();
  fakeFetch({ [`GET /api/runs/${RUN_DETAIL.run_id}/files/design_report.pdf`]: { response: () => new Response("pdf") } });
  render(<WithDownloads>{(downloads) => <ReportPanel detail={RUN_DETAIL} downloads={downloads} />}</WithDownloads>);
  expect(screen.getByRole("button", { name: "Download design_report.md" })).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: /Design report: G1 demo/ })).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Download design_report.pdf" }));
  await waitFor(() => expect(click).toHaveBeenCalledTimes(1));
});

test("a failed PDF download says why in the page", async () => {
  const user = userEvent.setup();
  fakeFetch({ [`GET /api/runs/${RUN_DETAIL.run_id}/files/design_report.pdf`]:
    { status: 409, json: { error: "busy", message: "The run is still active.", field_errors: [] } } });
  render(<WithDownloads>{(downloads) => <ReportPanel detail={RUN_DETAIL} downloads={downloads} />}</WithDownloads>);
  await user.click(screen.getByRole("button", { name: "Download design_report.pdf" }));
  expect(await screen.findByText("Could not download design_report.pdf: The run is still active.", { selector: ".download-failed" })).toBeInTheDocument();
});

test("no report says so", () => {
  const raw = rawRunDetail();
  raw.report_markdown = null;
  raw.files = [];
  render(<WithDownloads>{(downloads) => <ReportPanel detail={asRunDetail(raw)} downloads={downloads} />}</WithDownloads>);
  expect(screen.getByText(NO_REPORT_TEXT)).toBeInTheDocument();
  expect(screen.queryByRole("button")).toBeNull();
});

test("a report with no md or pdf listed shows the text and no buttons or empty paragraph", () => {
  const raw = rawRunDetail();
  raw.files = [];
  const { container } = render(<WithDownloads>{(downloads) => <ReportPanel detail={asRunDetail(raw)} downloads={downloads} />}</WithDownloads>);
  expect(screen.getByRole("heading", { name: /Design report: G1 demo/ })).toBeInTheDocument();
  expect(screen.queryByRole("button")).toBeNull();
  expect(container.querySelector("p:empty:not([role])")).toBeNull();
});
