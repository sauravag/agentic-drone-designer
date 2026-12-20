import { render, screen, within } from "@testing-library/react";
import { expect, test } from "vitest";
import { RUN_DETAIL } from "../test/fixtures";
import { ReportView } from "./ReportView";

test("renders the report as elements, never as HTML", () => {
  const { container } = render(<ReportView markdown={RUN_DETAIL.report_markdown!} />);
  expect(container.querySelector("a, img, script")).toBeNull();
  expect(screen.getByText(/<img src=x onerror=alert\(1\)>/)).toBeInTheDocument();
  expect(screen.getByRole("region", { name: "Report table 1" })).toHaveAttribute("tabindex", "0");
});

test("maps headings, lists, quotes and inline styles to elements", () => {
  const md = "# One\n\n## Two\n\n### Three\n\n#### Four\n\n##### Five\n\ntext **b** _e_ `c`\n\n- x\n- y\n\n> note";
  const { container } = render(<ReportView markdown={md} />);
  expect(screen.getByRole("heading", { level: 3, name: "One" })).toBeInTheDocument();
  expect(screen.getByRole("heading", { level: 4, name: "Two" })).toBeInTheDocument();
  expect(screen.getAllByRole("heading", { level: 5 }).map((h) => h.textContent)).toEqual(["Three", "Four", "Five"]);
  expect(container.querySelector("p strong")?.textContent).toBe("b");
  expect(container.querySelector("p em")?.textContent).toBe("e");
  expect(container.querySelector("p code")?.textContent).toBe("c");
  expect(within(screen.getByRole("list")).getAllByRole("listitem")).toHaveLength(2);
  expect(container.querySelector("blockquote")?.textContent).toBe("note");
});

test("a table has column headers and a numbered, focusable region each", () => {
  const md = "| A | B |\n|---|---|\n| 1 | 2 |\n\n| C |\n|---|\n| 3 |";
  render(<ReportView markdown={md} />);
  expect(screen.getAllByRole("columnheader").map((h) => [h.textContent, h.getAttribute("scope")]))
    .toEqual([["A", "col"], ["B", "col"], ["C", "col"]]);
  expect(screen.getByRole("region", { name: "Report table 2" })).toContainElement(screen.getByRole("cell", { name: "3" }));
});

test("links and images in the source stay plain text", () => {
  const { container } = render(<ReportView markdown={"[go](http://evil) ![pic](http://evil/x.png) <script>1</script>"} />);
  expect(container.querySelector("a, img, script")).toBeNull();
  expect(container.textContent).toContain("[go](http://evil) ![pic](http://evil/x.png) <script>1</script>");
});

test("an empty report renders nothing", () => {
  const { container } = render(<ReportView markdown="" />);
  expect(container.textContent).toBe("");
});
