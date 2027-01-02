import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { appendFileSync, cpSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { test } from "node:test";

// check-rules reads src/ and fonts/ beside its own folder: each case runs it on one small copy (the theme, one
// source file and the fonts) with one change, which is then undone.
const WEB = join(dirname(new URL(import.meta.url).pathname), "..");
const COPIED = ["scripts/check-rules.mjs", "src/theme", "src/lib/format.ts", "fonts"];

function check(root, change) {
  const tree = join(root, "tree");
  for (const path of COPIED) cpSync(join(WEB, path), join(tree, path), { recursive: true });
  change(tree);
  try {
    execFileSync(process.execPath, [join(tree, "scripts/check-rules.mjs")], { stdio: "pipe" });
    return "";
  } catch (e) {
    return String(e.stderr);
  } finally {
    rmSync(tree, { recursive: true, force: true });
  }
}
const edit = (root, path, from, to) => {
  const file = join(root, path), text = readFileSync(file, "utf8");
  assert.ok(text.includes(from), `${path} holds ${from}`);
  writeFileSync(file, text.replace(from, to));
};

test("the font rule refuses each way of leaving PP Supply Mono", () => {
  const cases = [
    [(r) => edit(r, "src/theme/tokens.css", '--font-mono: "Supply", ', '--font-mono: '), /--font-mono does not start with "Supply"/],
    [(r) => edit(r, "src/theme/tokens.css", "--font-mono:", '--font-display: "Arial", serif;\n  --font-mono:'), /--font-display does not start with "Supply"/],
    [(r) => edit(r, "src/theme/base.css", "Supply-Medium.otf", "Other-Medium.otf"), /no "Supply" @font-face from fonts\/Supply-Medium\.otf/],
    [(r) => rmSync(join(r, "fonts/Supply-Bold.otf")), /fonts\/Supply-Bold\.otf {2}missing/],
    [(r) => appendFileSync(join(r, "src/theme/code.css"), ".x { font-family: Arial; }\n"), /font-family outside theme\/base\.css/],
    [(r) => appendFileSync(join(r, "src/theme/code.css"), ".x { font: var(--size-dense) Arial; }\n"), /font shorthand without a --font-\* family/],
    [(r) => appendFileSync(join(r, "src/lib/format.ts"), 'export const a = { fontFamily: "Arial" };\n'), /a font family outside/],
    [(r) => appendFileSync(join(r, "src/lib/format.ts"), 'export const b = (c: { font: string }) => { c.font = "12px Arial"; };\n'), /a font family outside/],
    [(r) => appendFileSync(join(r, "src/lib/format.ts"), 'export const d = "font-[Arial]";\n'), /a font family outside/],
  ];
  const root = mkdtempSync(join(tmpdir(), "check-rules-font-"));
  try {
    for (const [change, refusal] of cases) assert.match(check(root, change), refusal);
  } finally {
    rmSync(root, { recursive: true, force: true });
  }
});

test("the font rule leaves the body's family, inherit and a numeric weight alone", () => {
  const root = mkdtempSync(join(tmpdir(), "check-rules-font-"));
  const out = check(root, (r) => {
    appendFileSync(join(r, "src/theme/code.css"), ".x { font-family: inherit; font: inherit; }\n");
    appendFileSync(join(r, "src/lib/format.ts"), 'export const w = "font-[550]";\nexport const c = (x: { font: string }) => { x.font = `12px ${getComputedStyle(document.body).fontFamily}`; };\n');
  });
  rmSync(root, { recursive: true, force: true });
  assert.doesNotMatch(out, /font/i);
});

test("the contrast rule refuses a text token under 4.5:1 on its surface", () => {
  const cases = [
    [(r) => edit(r, "src/theme/tokens.css", "--link: light-dark(#2B63D1,", "--link: light-dark(#306DE6,"), /light --link on frame is 3\.89:1/],
    [(r) => edit(r, "src/theme/tokens.css", "rgb(50 90 180 / 0.25)", "rgb(120 148 200 / 0.22)"), /dark --fg-faint on selection over popup is 3\.90:1/],
    [(r) => edit(r, "src/theme/tokens.css", "--selection-popup:", "--selection-other:"), /declares no --selection-popup/],
    [(r) => edit(r, "src/theme/base.css", ".bg-popup { --selection: var(--selection-popup); }", ""), /no \.bg-popup rule selecting with --selection-popup/],
    [(r) => appendFileSync(join(r, "src/lib/format.ts"), 'export const e = "hover:text-primary!";\n'), /text-primary \(a fill/],
    [(r) => appendFileSync(join(r, "src/lib/format.ts"), 'export const f = "text-primary-hover";\n'), /text-primary \(a fill/],
    [(r) => appendFileSync(join(r, "src/lib/format.ts"), 'export const g = "text-(--primary)";\n'), /text-primary \(a fill/],
  ];
  const root = mkdtempSync(join(tmpdir(), "check-rules-contrast-"));
  try {
    for (const [change, refusal] of cases) assert.match(check(root, change), refusal);
  } finally {
    rmSync(root, { recursive: true, force: true });
  }
});

// The rules whose patterns have missed before or hold many variants: a property on its own line in a style, a
// clickable element other than a row, a single-quoted or dynamic import, spacing, a stretched control.
test("the structure rules refuse each variant they guard", () => {
  const add = (body) => (r) => { mkdirSync(join(r, "src/widgets")); writeFileSync(join(r, "src/widgets/X.tsx"), body); };
  const cases = [
    [add('export const a = <div style={{\n  color: "x",\n}} />;\n'), /X\.tsx:2 {2}colour in an inline style/],
    [add('export const a = <div style={{ backgroundColor: c }} />;\n'), /colour in an inline style/],
    [add('export const a = <span onClick={f}>x</span>;\n'), /a clickable <span> without keyboard access/],
    [add('export const a = <li onClick={f} tabIndex={0}>x</li>;\n'), /a clickable <li> without keyboard access/],
    [add("import { Shell } from '../shell/Shell';\n"), /widgets\/ may not import shell\//],
    [add('export const a = () => import(`../shell/Shell`);\n'), /widgets\/ may not import shell\//],
    [add('export const a = <label onClick={f}>x</label>;\n'), /a clickable <label> without keyboard access/],
    [add('export const a = () => import("../shell/Shell");\n'), /widgets\/ may not import shell\//],
    [add('export const a = "px-5";\n'), /spacing px-5 off the design steps/],
    [add('export const a = "hover:bg-well/80";\n'), /bg-well names no colour of theme\/tokens\.css/],
    [add('export const a = "hover:gap-[10px]";\n'), /spacing hover:gap-\[10px\] off the design steps/],
    [add('export const a = <div style={{ padding: "10px" }} />;\n'), /inline padding 10px off the design steps/],
    [add('export const a = <TextButton className={x ? "h-9" : ""} />;\n'), /<TextButton> given a height by its caller/],
    [add('export const a = "md:h-8";\n'), /a viewport breakpoint sizing/],
  ];
  const root = mkdtempSync(join(tmpdir(), "check-rules-structure-"));
  try {
    for (const [change, refusal] of cases) assert.match(check(root, change), refusal);
    assert.equal(check(root, add("import { v } from '../theme/roles';\nexport const a = <span style={{\n  width: 4, outlineOffset: 2, backgroundSize: \"cover\",\n}} tabIndex={0} onKeyDown={f} onClick={f} className=\"p-(--gap) px-4 hover:bg-hover bg-island-alt/80 bg-transparent bg-none bg-cover bg-no-repeat bg-clip-text bg-left-top bg-gradient-to-r\" />;\n")), "");
  } finally {
    rmSync(root, { recursive: true, force: true });
  }
});
