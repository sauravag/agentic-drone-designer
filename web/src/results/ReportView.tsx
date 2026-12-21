import type { ReactNode } from "react";
import { parseReport, type Block, type Inline } from "./markdownBlocks";
import "./DataTable.css";
import "./Report.css";

// The Report tab sits under the results screen's h2 (the outcome heading; the tab panel adds no heading of its own),
// so report headings start at h3.
const HEADING_TAG = { 1: "h3", 2: "h4", 3: "h5", 4: "h5" } as const;

function Inlines({ inlines }: { inlines: Inline[] }): ReactNode {
  return inlines.map((inline, i) => {
    if (inline.kind === "strong") return <strong key={i}>{inline.text}</strong>;
    if (inline.kind === "em") return <em key={i}>{inline.text}</em>;
    if (inline.kind === "code") return <code key={i}>{inline.text}</code>;
    return inline.text;
  });
}

function TableBlock({ block, number }: { block: Extract<Block, { kind: "table" }>; number: number }) {
  return (
    <div className="report-table" role="region" tabIndex={0} aria-label={`Report table ${number}`}>
      <table className="data-table">
        <thead>
          <tr>{block.header.map((cell, c) => <th key={c} scope="col"><Inlines inlines={cell} /></th>)}</tr>
        </thead>
        <tbody>
          {block.rows.map((row, r) => (
            <tr key={r}>{row.map((cell, c) => <td key={c}><Inlines inlines={cell} /></td>)}</tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** The design report, rendered as React elements: no HTML, no links, no images. */
export function ReportView({ markdown }: { markdown: string }) {
  let tableCount = 0;
  return (
    <div className="report-view">
      {parseReport(markdown).map((block, i) => {
        if (block.kind === "heading") {
          const Tag = HEADING_TAG[block.level];
          return <Tag key={i}><Inlines inlines={block.inlines} /></Tag>;
        }
        if (block.kind === "paragraph") return <p key={i}><Inlines inlines={block.inlines} /></p>;
        if (block.kind === "quote") return <blockquote key={i}><Inlines inlines={block.inlines} /></blockquote>;
        if (block.kind === "ordered") {
          return <ol key={i}>{block.items.map((item, n) => <li key={n}><Inlines inlines={item} /></li>)}</ol>;
        }
        if (block.kind === "list") {
          return <ul key={i}>{block.items.map((item, n) => <li key={n}><Inlines inlines={item} /></li>)}</ul>;
        }
        tableCount += 1;
        return <TableBlock key={i} block={block} number={tableCount} />;
      })}
    </div>
  );
}
