import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { appendFileSync, cpSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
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
