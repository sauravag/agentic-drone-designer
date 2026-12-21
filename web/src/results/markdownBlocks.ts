/**
 * The design report's markdown subset (src/agent/report.py) as data: headings, paragraphs, `- ` lists, `> ` quotes,
 * pipe tables, and **strong**, _em_ / *em* and `code`. Everything else is plain text; nothing is ever interpreted as
 * HTML, a link or an image. Every scan moves forward only (a failed closer search is remembered), so parsing is linear.
 */

export type Inline = { kind: "text" | "strong" | "em" | "code"; text: string };

export type Block =
  | { kind: "heading"; level: 1 | 2 | 3 | 4; inlines: Inline[] }
  | { kind: "paragraph"; inlines: Inline[] }
  | { kind: "list"; items: Inline[][] }
  | { kind: "ordered"; items: Inline[][] }
  | { kind: "quote"; inlines: Inline[] }
  | { kind: "table"; header: Inline[][]; rows: Inline[][][] };

const MAX_HEADING_LEVEL = 4;
const MAX_HASHES = 6;
const ENTITIES: Record<string, string> = { lt: "<", gt: ">", amp: "&", quot: '"', "#39": "'" };
const ENTITY_SOURCE = "&(lt|gt|amp|quot|#39);"; // one definition for the global decoder and the sticky scanner
const ENTITY = new RegExp(ENTITY_SOURCE, "y");
const PUNCTUATION = /[!-/:-@[-`{-~]/;
const WORD_CHAR = /[\p{L}\p{N}]/u;
const SPACE = /\s/;

/** Decodes `&lt; &gt; &amp; &quot; &#39;` once, in a single pass. */
export function decodeEntities(text: string): string {
  return text.replace(new RegExp(ENTITY_SOURCE, "g"), (m, name: string) => ENTITIES[name] ?? m);
}

/** A text run: `\` before ASCII punctuation is that character, entities are decoded, in one pass. */
function plain(raw: string): string {
  let out = "";
  let i = 0;
  while (i < raw.length) {
    const ch = raw.charAt(i);
    const next = raw.charAt(i + 1);
    if (ch === "\\" && next !== "" && PUNCTUATION.test(next)) { out += next; i += 2; continue; }
    if (ch === "&") {
      ENTITY.lastIndex = i;
      const m = ENTITY.exec(raw);
      if (m) { out += ENTITIES[m[1] ?? ""] ?? ""; i += m[0].length; continue; }
    }
    out += ch;
    i += 1;
  }
  return out;
}

type Marker = "`" | "**" | "*" | "_";
type Run = Exclude<Inline["kind"], "text">;
const KIND: Record<Marker, Run> = { "`": "code", "**": "strong", "*": "em", _: "em" };

/** Index of the closing marker for content starting at `from`, or -1. Escapes are skipped (not in code). */
function findCloser(s: string, marker: Marker, from: number): number {
  for (let j = from; j < s.length; j++) {
    const ch = s.charAt(j);
    if (marker !== "`" && ch === "\\") { j += 1; continue; }
    if (!s.startsWith(marker, j)) continue;
    if (marker === "`") return j;
    if (j === from || SPACE.test(s.charAt(j - 1))) continue; // empty content or a space before the closer
    if (marker === "_" && WORD_CHAR.test(s.charAt(j + 1))) continue; // snake_case is not emphasis
    return j;
  }
  return -1;
}

function opensAt(s: string, i: number): Marker | null {
  const ch = s.charAt(i);
  if (ch === "`") return "`";
  if (ch !== "*" && ch !== "_") return null;
  // inside a word (`\u03a622.5*7.6mm`, `snake_case`) a star or underscore is just a character
  if (i > 0 && WORD_CHAR.test(s.charAt(i - 1))) return null;
  if (ch === "_") return "_";
  return s.charAt(i + 1) === "*" ? "**" : "*";
}

/** Merges adjacent text runs and drops empty ones. */
function pushText(out: Inline[], text: string): void {
  if (text === "") return;
  const last = out[out.length - 1];
  if (last?.kind === "text") out[out.length - 1] = { kind: "text", text: last.text + text };
  else out.push({ kind: "text", text });
}

export function parseInlines(text: string): Inline[] {
  const out: Inline[] = [];
  const noCloserAfter = new Set<Marker>(); // a failed search holds for every later opener too
  let rawStart = 0;
  let i = 0;
  while (i < text.length) {
    if (text.charAt(i) === "\\") { i += 2; continue; }
    const marker = opensAt(text, i);
    if (marker === null) { i += 1; continue; }
    const contentStart = i + marker.length;
    const canOpen = marker === "`" || (contentStart < text.length && !SPACE.test(text.charAt(contentStart)));
    const close = canOpen && !noCloserAfter.has(marker) ? findCloser(text, marker, contentStart) : -1;
    if (close < 0) {
      if (canOpen) noCloserAfter.add(marker);
      i += marker.length; // an unclosed (or empty) marker stays literal
      continue;
    }
    pushText(out, plain(text.slice(rawStart, i)));
    const body = text.slice(contentStart, close);
    out.push({ kind: KIND[marker], text: marker === "`" ? body : plain(body) });
    i = close + marker.length;
    rawStart = i;
  }
  pushText(out, plain(text.slice(rawStart)));
  return out;
}

// ---- blocks ----

function headingOf(line: string): { level: 1 | 2 | 3 | 4; text: string } | null {
  let hashes = 0;
  while (hashes <= MAX_HASHES && line.charAt(hashes) === "#") hashes += 1;
  if (hashes < 1 || hashes > MAX_HASHES || line.charAt(hashes) !== " ") return null;
  const level = Math.min(hashes, MAX_HEADING_LEVEL) as 1 | 2 | 3 | 4;
  return { level, text: line.slice(hashes + 1).trim() };
}

// Sub-bullets (indented `- `) stay flat: the report never nests, so they read as top-level items.
const isListLine = (line: string): boolean => line.trimStart().startsWith("- ");
const ORDERED_PREFIX = /^\d{1,9}\. /;
const isOrderedLine = (line: string): boolean => ORDERED_PREFIX.test(line);
const isQuoteLine = (line: string): boolean => line.startsWith("> ");
const isTableLine = (line: string): boolean => line.startsWith("|");

function isSeparator(line: string): boolean {
  if (!line.startsWith("|") || !line.includes("-")) return false;
  for (const ch of line) if (ch !== "|" && ch !== "-" && ch !== ":" && ch !== " " && ch !== "\t") return false;
  return true;
}

/** Cells of one `|`-led line: split on unescaped `|`, `\|` becomes `|`. */
function splitCells(line: string): string[] {
  const cells: string[] = [];
  let cell = "";
  for (let i = 1; i < line.length; i++) {
    const ch = line.charAt(i);
    if (ch === "\\" && line.charAt(i + 1) === "|") { cell += "|"; i += 1; }
    else if (ch === "|") { cells.push(cell); cell = ""; }
    else cell += ch;
  }
  if (cell.trim() !== "") cells.push(cell); // a trailing `|` leaves nothing after it
  return cells;
}

// A row longer than the header loses its extra cells (the report's tables are rectangular; a stray `|` is the cause).
const cellInlines = (cell: string): Inline[] => parseInlines(cell.trim());

function fitRow(line: string, width: number): Inline[][] {
  const cells = splitCells(line).map(cellInlines).slice(0, width);
  while (cells.length < width) cells.push([]);
  return cells;
}

const startsOtherBlock = (lines: string[], i: number): boolean => {
  const line = lines[i] ?? "";
  return headingOf(line) !== null || isListLine(line) || isOrderedLine(line) || isQuoteLine(line)
    || (isTableLine(line) && isSeparator(lines[i + 1] ?? "") && !isSeparator(line));
};

export function parseReport(markdown: string): Block[] {
  const lines = markdown.split(/\r?\n/).map((l) => l.trimEnd());
  const blocks: Block[] = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i] ?? "";
    if (line.trim() === "") { i += 1; continue; }
    const heading = headingOf(line);
    if (heading) {
      blocks.push({ kind: "heading", level: heading.level, inlines: parseInlines(heading.text) });
      i += 1;
    } else if (isListLine(line)) {
      const items: Inline[][] = [];
      for (; i < lines.length && isListLine(lines[i] ?? ""); i++) items.push(parseInlines((lines[i] ?? "").trimStart().slice(2).trim()));
      blocks.push({ kind: "list", items });
    } else if (isOrderedLine(line)) {
      const items: Inline[][] = [];
      for (; i < lines.length && isOrderedLine(lines[i] ?? ""); i++) {
        items.push(parseInlines((lines[i] ?? "").replace(ORDERED_PREFIX, "").trim()));
      }
      blocks.push({ kind: "ordered", items });
    } else if (isQuoteLine(line)) {
      const parts: string[] = [];
      for (; i < lines.length && isQuoteLine(lines[i] ?? ""); i++) parts.push((lines[i] ?? "").slice(2).trim());
      blocks.push({ kind: "quote", inlines: parseInlines(parts.join(" ")) });
    } else if (isTableLine(line) && !isSeparator(line) && isSeparator(lines[i + 1] ?? "")) {
      const width = splitCells(line).length;
      const header = fitRow(line, width);
      const rows: Inline[][][] = [];
      for (i += 2; i < lines.length && isTableLine(lines[i] ?? ""); i++) rows.push(fitRow(lines[i] ?? "", width));
      blocks.push({ kind: "table", header, rows });
    } else {
      const parts: string[] = [line.trim()];
      for (i += 1; i < lines.length && (lines[i] ?? "").trim() !== "" && !startsOtherBlock(lines, i); i++) {
        parts.push((lines[i] ?? "").trim());
      }
      blocks.push({ kind: "paragraph", inlines: parseInlines(parts.join(" ")) });
    }
  }
  return blocks;
}
