// lib/ansi.ts: a Paper log's ANSI escape sequences as styled runs, with every escape removed from the text.
import assert from "node:assert/strict";
import { test } from "node:test";
import { loader } from "./load.mjs";

const { ansiRuns } = await loader().namespace("lib/ansi.ts");
const E = "\x1b";

test("a Nautilus warning line: bold timestamp, yellow body, reset", () => {
  assert.deepEqual(ansiRuns(`${E}[1m2026-12-10T04:04:12Z${E}[0m ${E}[1;33m[WARN] Residual Position${E}[0m\n`), [
    { text: "2026-12-10T04:04:12Z", tone: null, strong: true },
    { text: " ", tone: null, strong: false },
    { text: "[WARN] Residual Position", tone: "misses", strong: true },
    { text: "\n", tone: null, strong: false },
  ]);
});

test("red, green and yellow map to a tone; blue, magenta, cyan and white keep the text colour", () => {
  const tone = (code) => ansiRuns(`${E}[${code}mx${E}[0m`)[0].tone;
  assert.deepEqual(["1;31", "92", "94", "35", "36", "37"].map(tone), ["fail", "meets", null, null, null, null]);
});

test("unknown and non-SGR sequences are stripped, plain text passes through", () => {
  const text = ansiRuns(`a${E}[2K${E}[5;10Hb${E}]0;title${E}\\c${E}[38;5;208md${E}(e${E}`).map((r) => r.text).join("");
  assert.equal(text, "abcd(e");
  assert.deepEqual(ansiRuns(`${E}[38;5;31mx`), [{ text: "x", tone: null, strong: false }], "a 256-colour index is no colour");
  assert.deepEqual(ansiRuns("plain line"), [{ text: "plain line", tone: null, strong: false }]);
  assert.deepEqual(ansiRuns(""), []);
});
