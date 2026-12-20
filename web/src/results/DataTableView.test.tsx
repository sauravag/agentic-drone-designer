import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test } from "vitest";
import type { DataTable } from "../api/types";
import { RUN_DETAIL } from "../test/fixtures";
import { DataTableView, EMPTY_TABLE_TEXT, TABLE_PAGE_ROWS, TextList, showAllLabel } from "./DataTableView";

function longTable(count: number): DataTable {
  return { columns: ["Part", "Item"], rows: Array.from({ length: count }, (_, i) => [`p${i}`, "x"]) };
}

test("renders columns and rows as text with a caption", () => {
  const bom = RUN_DETAIL.tables.bom!;
  render(<DataTableView table={bom} caption="Parts" />);
  const table = screen.getByRole("table", { name: "Parts" });
  expect(within(table).getAllByRole("columnheader").map((c) => c.textContent)).toEqual(bom.columns);
  expect(within(table).getByText("<img src=x onerror=alert(1)>")).toBeInTheDocument();
  expect(table.querySelector("img")).toBeNull();
  expect(within(table).getAllByRole("columnheader")[0]).toHaveAttribute("scope", "col");
});

test("key-value tables use row headers", () => {
  render(<DataTableView table={RUN_DETAIL.tables.sizing!} caption="Sizing" rowHeaders />);
  const headers = screen.getAllByRole("rowheader");
  expect(headers.map((h) => h.textContent)).toEqual(RUN_DETAIL.tables.sizing!.rows.map((r) => r[0]));
  expect(headers[0]).toHaveAttribute("scope", "row");
});

test("a long table shows 100 rows and Show all", async () => {
  const user = userEvent.setup();
  render(<DataTableView table={longTable(250)} caption="Parts" />);
  expect(screen.getAllByRole("row")).toHaveLength(TABLE_PAGE_ROWS + 1);
  await user.click(screen.getByRole("button", { name: "Show all 250 rows" }));
  expect(screen.getAllByRole("row")).toHaveLength(251);
  expect(screen.queryByRole("button")).toBeNull();
  expect(screen.getByRole("region", { name: "Parts" })).toHaveFocus();
});

test("a 10,000-row table renders only 100 rows until Show all", async () => {
  const user = userEvent.setup();
  const { container } = render(<DataTableView table={longTable(10000)} caption="Big" />);
  expect(container.querySelectorAll("tbody tr")).toHaveLength(100);
  expect(screen.getByRole("button", { name: showAllLabel(10000) })).toBeInTheDocument();
  await user.click(screen.getByRole("button"));
  expect(container.querySelectorAll("tbody tr")).toHaveLength(10000);
});

test("exactly 100 rows has no Show all button", () => {
  render(<DataTableView table={longTable(100)} caption="Parts" />);
  expect(screen.queryByRole("button")).toBeNull();
});

test("the scroll region is keyboard reachable and named", () => {
  render(<DataTableView table={longTable(3)} caption="Parts" />);
  const region = screen.getByRole("region", { name: "Parts" });
  expect(region).toHaveAttribute("tabindex", "0");
  expect(region).toHaveClass("table-scroll");
});

test("an empty table says so", () => {
  render(<DataTableView table={{ columns: ["A"], rows: [] }} caption="Parts" />);
  expect(screen.getByText(EMPTY_TABLE_TEXT)).toBeInTheDocument();
  expect(screen.queryByRole("table")).toBeNull();
});

test("a text list renders items, and nothing when empty", () => {
  const { container, rerender } = render(<TextList items={["a", "<b>"]} label="Notes" />);
  expect(within(screen.getByRole("list", { name: "Notes" })).getAllByRole("listitem").map((i) => i.textContent)).toEqual(["a", "<b>"]);
  rerender(<TextList items={[]} label="Notes" />);
  expect(container).toBeEmptyDOMElement();
});

test("ragged rows are fitted to the column count", () => {
  const table: DataTable = { columns: ["A", "B"], rows: [["only"], ["1", "2", "3"]] };
  render(<DataTableView table={table} caption="Ragged" />);
  const rows = screen.getAllByRole("row").slice(1);
  expect(rows.map((r) => within(r).getAllByRole("cell").map((c) => c.textContent))).toEqual([["only", ""], ["1", "2"]]);
});

test("the table carries the shared data-table class", () => {
  render(<DataTableView table={longTable(1)} caption="Parts" />);
  expect(screen.getByRole("table")).toHaveClass("data-table");
});
