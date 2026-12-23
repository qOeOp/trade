// A shown run's reads: the backtest report asked again after a failure, and a paper run's health gaps.
import assert from "node:assert/strict";
import { test } from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { loader, namespace } from "./load.mjs";

// The shown backtest's report (state/backtest.ts): a read that failed is asked again each time it is shown again
// (#3683), once however many parts of the page show it, and one that succeeded never at the same trial row.
{
  const failed = { kind: "absent", message: "TypeError: Failed to fetch" }, oom = { kind: "refused", code: "OUT_OF_MEMORY", message: "m" };
  const report = { kind: "ready", body: "r" };

  const ADDRESS = "/api/trial?trial_id=7&at=c1";

  async function page(answers) {
    const asked = [], scope = { ledger_commit: "c1" };
    const { useBacktest } = await namespace("state/backtest.ts", { sources: ["state/reads"], packages: [], stubs: {
      react: { useEffect: (f) => f() },
      "state/atom": { atom: (initial) => { let value = initial; return { get: () => value, set: (next) => { value = next; } }; }, useAtom: (a) => a.get() },
      "model/view": { useView: () => ({ scope }) },
      "state/shown": { useShown: () => ({ trial: { trial_id: 7 } }) },
      "model/backtest": { backtest: (r) => r },
      "lib/transport": { getJson: async (url) => { asked.push(url); return answers.shift(); } } } });
    /** The panel shown: two parts of it, each running its effect. */
    const show = async () => { useBacktest(); useBacktest(); await new Promise((done) => setImmediate(done)); };
    return { asked, scope, show };
  }

  for (const [name, answer] of [["failed", failed], ["out of memory", oom]]) {
    test(`a ${name} read is asked again when shown again, and kept once it succeeds`, async () => {
      const p = await page([answer, report]);
      await p.show();
      assert.deepEqual(p.asked, [ADDRESS], "asked once by both parts");
      await p.show();
      p.scope.ledger_commit = "c2";
      await p.show();
      assert.deepEqual(p.asked, [ADDRESS, ADDRESS]);
      const moved = await page([answer, report]);
      await moved.show();
      moved.scope.ledger_commit = "c2";
      await moved.show();
      assert.deepEqual(moved.asked, [ADDRESS, ADDRESS.replace("c1", "c2")], "at the commit the view is then at");
    });
  }
}

// The Paper toolbar's RunHealth shows missing bars and protection gaps as separate counts, never one under the other's name.
{
  const empty = () => null;
  const graph = loader({ stubs: {
    "state/timeZone": { useTimeZone: () => "UTC" },
    "ui/hooks/useNow": { useNow: () => 0 },
    "widgets/runs/RunTile": { Ended: empty, health: () => ({ tone: "meets", text: "Paper running", late: false }) },
    "widgets/runs/RunRow": { RunRow: empty },
    "widgets/paper/PaperHistory": { PaperHistory: empty },
    "widgets/paper/Exceptions": { exceptionsText: () => "", raised: () => 0 },
    "ui/TextButton": { TextButton: empty },
    "state/researchLines": { useResearchLines: () => ({ lines: [] }) },
    "state/selection": { isKnown: () => true },
    "state/paperStream": { tradesTab: { set: empty } },
  } });
  const { RunHealth } = await graph.namespace("widgets/paper/RunPicker.tsx");
  const render = (missing_bars, protection_gaps) => {
    const run = { paper_id: 1, candidate: "c@1", state: "running", readings: { missing_bars, protection_gaps, exceptions: 0, last_bar_ns: null, started_ns: null } };
    return renderToStaticMarkup(createElement(RunHealth, { run, now: 0, failures: null }));
  };

  test("both kinds of gap show, each with its own count", () => {
    const html = render(2, 3);
    assert.match(html, /2 missing bars/);
    assert.match(html, /3 protection gaps/);
    assert.doesNotMatch(html, />5 /);
  });

  test("#4912: a run continuing a chain shows its own age, not the time since the chain's first run", () => {
    const hour = 3600e9, run = { paper_id: 4, candidate: "c@1", state: "running", readings: { missing_bars: 0, protection_gaps: 0, exceptions: 0, last_bar_ns: null, started_ns: 96 * hour } };
    const html = renderToStaticMarkup(createElement(RunHealth, { run, now: 101 * hour / 1e6, failures: null }));
    assert.match(html, /5h/);
    assert.doesNotMatch(html, /4d/);
  });

  test("one kind alone shows only that kind", () => {
    assert.match(render(0, 3), /3 protection gaps/);
    assert.doesNotMatch(render(0, 3), /missing bar/);
    assert.match(render(2, 0), /2 missing bars/);
    assert.doesNotMatch(render(2, 0), /protection gap/);
  });
}
