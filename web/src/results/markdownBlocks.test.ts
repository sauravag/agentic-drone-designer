import { describe, expect, test } from "vitest";
import { decodeEntities, parseInlines, parseReport, type Inline } from "./markdownBlocks";

const t = (text: string): Inline => ({ kind: "text", text });
const MAX_PARSE_MS = 5000; // generous: a quadratic parser would take minutes on these inputs

describe("parseReport", () => {
  test("headings, paragraphs, lists, quotes and tables become blocks", () => {
    const md = "# Design report: X\n\nRun `id` · **converged**\nafter 2\n\n- one\n- two\n\n> **Experimental**\n\n| A | B |\n|---|---|\n| 1 \\| 2 | y |\n";
    expect(parseReport(md)).toEqual([
      { kind: "heading", level: 1, inlines: [t("Design report: X")] },
      { kind: "paragraph", inlines: [t("Run "), { kind: "code", text: "id" }, t(" · "),
        { kind: "strong", text: "converged" }, t(" after 2")] },
      { kind: "list", items: [[t("one")], [t("two")]] },
      { kind: "quote", inlines: [{ kind: "strong", text: "Experimental" }] },
      { kind: "table", header: [[t("A")], [t("B")]], rows: [[[t("1 | 2")], [t("y")]]] },
    ]);
  });

  test("heading levels 5 and 6 clamp to 4; seven hashes or no space is a paragraph", () => {
    const levels = parseReport("##### a\n\n###### b\n\n####### c\n\n#d").map((b) => (b.kind === "heading" ? b.level : b.kind));
    expect(levels).toEqual([4, 4, "paragraph", "paragraph"]);
  });

  test("a table row is fitted to the header's width", () => {
    const [table] = parseReport("| A | B |\n|---|---|\n| 1 |\n| 1 | 2 | 3 |\n");
    expect(table).toEqual({ kind: "table", header: [[t("A")], [t("B")]],
      rows: [[[t("1")], []], [[t("1")], [t("2")]]] });
  });

  test("a separator line without a header is a paragraph", () => {
    expect(parseReport("|---|---|")).toEqual([{ kind: "paragraph", inlines: [t("|---|---|")] }]);
  });

  test("a long report keeps every line", () => {
    const md = Array.from({ length: 3000 }, (_, n) => `- item ${n}`).join("\n");
    const [list] = parseReport(md);
    expect(list?.kind === "list" && list.items.length).toBe(3000);
  });

  test("a heading or list line interrupts a paragraph; a quote joins its lines", () => {
    expect(parseReport("text\n## H\n> a\n> b").map((b) => b.kind)).toEqual(["paragraph", "heading", "quote"]);
    expect(parseReport("> a\n> b")).toEqual([{ kind: "quote", inlines: [t("a b")] }]);
  });

  test("empty input and CRLF line endings", () => {
    expect(parseReport("")).toEqual([]);
    expect(parseReport("# A\r\n\r\ntext\r\n").map((b) => b.kind)).toEqual(["heading", "paragraph"]);
  });

  test("the generator's _none_ placeholder is emphasis", () => {
    expect(parseReport("_none_")).toEqual([{ kind: "paragraph", inlines: [{ kind: "em", text: "none" }] }]);
  });
});

describe("lists and cells", () => {
  test("`1. ` lines make an ordered list", () => {
    expect(parseReport("1. one\n2. two\n10. ten")).toEqual([{ kind: "ordered", items: [[t("one")], [t("two")], [t("ten")]] }]);
  });

  test("indented sub-bullets stay flat as top-level items", () => {
    expect(parseReport("- a\n  - b\n    - c")).toEqual([{ kind: "list", items: [[t("a")], [t("b")], [t("c")]] }]);
    expect(parseReport("1. x\n   - y")).toEqual([
      { kind: "ordered", items: [[t("x")]] }, { kind: "list", items: [[t("y")]] }]);
  });

  test("cells beyond the header's width are dropped, not shown", () => {
    const [table] = parseReport("| A |\n|---|\n| 1 | extra | more |");
    expect(table).toEqual({ kind: "table", header: [[t("A")]], rows: [[[t("1")]]] });
  });
});

describe("parseInlines", () => {
  const MODEL = "Φ22.5*7.6mm vs Φ28*10mm";

  test("a star inside a word is not emphasis: paragraph, list item and table cell", () => {
    expect(parseReport(MODEL)).toEqual([{ kind: "paragraph", inlines: [t(MODEL)] }]);
    expect(parseReport(`- ${MODEL}`)).toEqual([{ kind: "list", items: [[t(MODEL)]] }]);
    expect(parseReport(`| H |\n|---|\n| ${MODEL} |`)).toEqual([{ kind: "table", header: [[t("H")]], rows: [[[t(MODEL)]]] }]);
  });

  test("escapes and entities read as the characters they stand for", () => {
    expect(parseInlines("\\[x\\](javascript:alert(1)) &lt;img src=x onerror=alert(1)&gt; \\\\ _none_")).toEqual([
      t("[x](javascript:alert(1)) <img src=x onerror=alert(1)> \\ "), { kind: "em", text: "none" }]);
  });

  test("links, images and raw html stay literal text", () => {
    expect(parseInlines("[a](http://x) ![alt](http://y) <b>z</b>")).toEqual([t("[a](http://x) ![alt](http://y) <b>z</b>")]);
  });

  test("an unclosed marker stays literal text", () => {
    expect(parseInlines("**open `tick _under *star")).toEqual([t("**open `tick _under *star")]);
  });

  test("code is verbatim and strong, em markers inside are ignored", () => {
    expect(parseInlines("`**a** &lt;`")).toEqual([{ kind: "code", text: "**a** &lt;" }]);
  });

  test("em with stars, and snake_case words are not emphasis", () => {
    expect(parseInlines("*x* wing_loading_n 2 * 3 * 4")).toEqual([{ kind: "em", text: "x" }, t(" wing_loading_n 2 * 3 * 4")]);
  });

  test("an escaped marker does not close strong", () => {
    expect(parseInlines("**a\\*\\*b**")).toEqual([{ kind: "strong", text: "a**b" }]);
  });

  test("a trailing backslash and empty input", () => {
    expect(parseInlines("a\\")).toEqual([t("a\\")]);
    expect(parseInlines("")).toEqual([]);
  });

  test("decodeEntities handles only the five listed entities, once", () => {
    expect(decodeEntities("&lt;&gt;&amp;&quot;&#39; &copy; &amp;lt;")).toBe("<>&\"' &copy; &lt;");
  });
});

describe("robustness", () => {
  const pathological: [string, string][] = [
    ["stars", "*".repeat(50_000)],
    ["unclosed bold", "**a ".repeat(25_000)],
    ["backticks", "`".repeat(50_001)],
    ["underscores", "_a".repeat(25_000)],
    ["brackets and backslashes", "\\[".repeat(25_000) + "[".repeat(25_000)],
    ["pipes", "|" + " a |".repeat(25_000)],
  ];

  test.each(pathological)("a pathological line (%s) parses and keeps its text bounded", (_name, line) => {
    const started = performance.now();
    const blocks = parseReport(`${line}\n\n| ${line} |\n|---|\n| ${line} |\n`);
    expect(performance.now() - started).toBeLessThan(MAX_PARSE_MS);
    expect(blocks.length).toBeGreaterThan(0);
    const inlines = parseInlines(line);
    expect(inlines.reduce((n, i) => n + i.text.length, 0)).toBeLessThanOrEqual(line.length);
  });

  test("a 2 MB report parses to the expected number of blocks", () => {
    const section = "## Heading\n\nRun `id` · **bold** _em_ text\n\n| A | B |\n|---|---|\n| 1 | 2 |\n\n- a\n- b\n\n> q\n\n";
    const md = section.repeat(Math.ceil((2 * 1024 * 1024) / section.length));
    const started = performance.now();
    const blocks = parseReport(md);
    expect(performance.now() - started).toBeLessThan(MAX_PARSE_MS);
    expect(blocks.length % 5).toBe(0);
    expect(blocks.length).toBeGreaterThan(5000);
  });
});
