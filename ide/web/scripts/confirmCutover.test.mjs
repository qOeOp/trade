// The move to a later version line is the user's to confirm on the IDE's page (docs/plans/product-distribution-
// 20261208.zh.md §4.4, §4.7): it names the line the version starts, says what the move ends (the ledger in use, kept
// as an archive for good when it is not published; Paper's runs) and only then writes the confirmation.
import assert from "node:assert/strict";
import { test } from "node:test";
import { hooks, text, walk } from "./harness.mjs";
import { namespace } from "./load.mjs";

const stubs = (asked = []) => ({
  "lib/setupApi": { readLedger: async () => null, confirmCutover: async (v) => { asked.push(v); return { code: "X", message: "" }; }, withdrawCutover: async () => null },
  "state/ledgerPages": { showLedger() {} }, "state/paper": { usePaperRuns: () => null },
  "ui/Field": { FormButton: function FormButton() { return null; } }, "ui/primitives": { PANEL: "", SCRIM: "" },
  "widgets/FirstRun": { Failure: () => null }, "radix-ui": { Dialog: {} } });
const ledger = (over = {}) => ({ state: "done", local: true, repository: null, line: "v0.9", cutover: null, ...over });

test("a version's line is the one deploy/generation.py names", async () => {
  const { lineOf } = await namespace("widgets/ledger/ConfirmCutover.tsx", { stubs: stubs() });
  assert.equal(lineOf("0.10.0"), "v0.10");
  assert.equal(lineOf("1.2.3"), "v1");
  assert.equal(lineOf("0.10"), null);
});

test("what the move ends: an unpublished ledger kept for good, a published one's main replaced, and the Paper runs", async () => {
  const { Ends } = await namespace("widgets/ledger/ConfirmCutover.tsx", { stubs: stubs() });
  const kept = text(Ends({ ledger: ledger(), running: [] }));
  assert.match(kept, /ledger of line v0\.9 stops taking research/);
  assert.match(kept, /archive on this computer, with every earlier line's, for good/);
  assert.match(kept, /No Paper run is running/);
  const published = text(Ends({ ledger: ledger({ local: false, repository: "owner/research" }), running: ["cs-a", "#7"] }));
  assert.match(published, /branch v0\.9 of owner\/research, whose main the new line's ledger replaces/);
  assert.match(published, /2 Paper runs are stopped and sealed: cs-a, #7/);
  assert.match(text(Ends({ ledger: ledger(), running: null })), /cannot be read just now/);
});

test("a ledger that cannot be read offers no move and claims nothing about it", async () => {
  const runner = hooks({ effects: "every" }), asked = [];
  const refused = ledger({ local: false, repository: null, refusal: { code: "LEDGER_UNAVAILABLE", message: "restarting" } });
  const { ConfirmCutover } = await namespace("widgets/ledger/ConfirmCutover.tsx", { stubs: { ...stubs(asked),
    react: runner.react, "lib/setupApi": { readLedger: async () => refused, confirmCutover: async () => null, withdrawCutover: async () => null } } });
  const props = { version: "0.10.0", close() {} };
  runner.render(ConfirmCutover, props);
  await new Promise((resolve) => setTimeout(resolve, 0));
  const tree = runner.settle(ConfirmCutover, props);
  assert.match(text(tree), /cannot be read just now/);
  assert.doesNotMatch(text(tree), /forced push|Move to version/);
  assert.equal(walk(tree).filter((node) => node.type?.name === "FormButton").length, 1, "only Close");
});
