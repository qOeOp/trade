// Pure model readings the pages show: one section per module, each with its own imports' module map.
import assert from "node:assert/strict";
import { test } from "node:test";
import { loader, namespace } from "./load.mjs";

// A Live run's settings as the page sends them (model/liveSettings.ts): what Live's run_config takes.
{
  const { brakeFraction, durationSeconds } = await namespace("model/liveSettings.ts", { sources: [], packages: [] });

  test("the brake is sent as a fraction and the duration field's 0 as no duration", () => {
    assert.deepEqual(["15", "15.00001", ".5"].map(brakeFraction), [0.15, 0.15, 0.005]);
    assert.deepEqual(["", "0", "60"].map(durationSeconds), [null, null, 60], "0 is the field's empty value, never a refused 0 s");
    assert.deepEqual(["-5", "1.5", "x"].map(durationSeconds), [undefined, undefined, undefined]);
  });
}

// A run whose trades won and never lost has a profit factor without a finite value, not a missing one (model/account.ts).
{
  const { tradeStats } = await loader().namespace("model/account.ts");
  const trade = (pnl) => ({ pnl, long: true, opened: 0, closed: 60_000, how: "other" });
  const stats = (...pnl) => tradeStats({ start: null, end: 0, trades: pnl.map(trade) }, []).profitFactor;

  test("profit factor: wins over losses, unbounded with no loss, missing with neither", () => {
    assert.equal(stats(30, -10), 3);
    assert.equal(stats(30, 5), Infinity);
    assert.equal(stats(), null);
    assert.equal(stats(-5), 0);
  });

  test("as the report's trade_structure: a break-even trade is a loss, the hold is the closed trades' median", () => {
    const held = (pnl, minutes) => ({ pnl, long: true, opened: 0, closed: minutes * 60_000, how: "other" });
    const s = tradeStats({ start: null, end: 0, trades: [held(30, 1), held(0, 2), held(-10, 9), held(null, 100)] }, []);
    assert.equal(s.avgLoss, -5);
    assert.equal(s.streak, 2);
    assert.equal(s.winRate, 1 / 3);
    assert.equal(s.hold, 2 * 60_000);
    assert.equal(tradeStats({ start: null, end: 0, trades: [] }, []).hold, null);
  });
}

// The Market page's local marks (model/marketLocal.ts): the contracts `/api/market/local` says the market directory
// holds bars of, as serve's Product.local gives them from `market coverage`.
{
  const m = await namespace("model/marketLocal.ts");
  const reply = { market_day: "2026-11-20", contracts: [
    { symbol: "BTCUSDT", first_open_ms: 1683304200000, last_open_ms: 1795219140000 },
    { symbol: "币安人生USDT", first_open_ms: 1759276800000, last_open_ms: 1795219140000 }] };

  test("a coin is marked when the market directory holds its contract's bars; a group counts its held coins", () => {
    const held = m.heldBy(reply);
    assert.equal(held.get("BTCUSDT").first_open_ms, 1683304200000);
    assert.equal(held.has("ETHUSDT"), false);
    assert.equal(m.heldCount(held, ["BTCUSDT", "ETHUSDT", "币安人生USDT"]), 2);
    assert.equal(m.heldCount(held, ["ETHUSDT"]), 0);
    assert.equal(m.heldCount(null, ["BTCUSDT"]), null, "unknown while the server has not answered or refused");
    assert.equal(m.heldWords(held.get("BTCUSDT"), reply.market_day),
      "Local market (2026-11-20): bars from 2023-05-05 to 2026-11-20, so a replay can run on it here");
  });
}

// The Live run a page shows (model/runSelection.ts) for a version and a chosen run ID.
{
  const { shownLiveRun } = await namespace("model/runSelection.ts", { packages: [] });
  const run = (id, candidate, observedNs) => ({ id, candidate, evidence: [{ source: "lifecycle", observedNs }] });
  const runs = [run("7", "a@1", "1000"), run("web-later", "a@1", "3000"), run("web-other", "b@1", "9000")];

  test("Live uses its own string identity and keeps the exact user choice within a version", () => {
    assert.equal(shownLiveRun(runs, "a@1", "7"), runs[0]);
    assert.equal(shownLiveRun(runs, "a@1", 7), runs[1], "a numeric Paper ID cannot select a string Live ID");
    assert.equal(shownLiveRun(runs, "a@1", "web-other"), runs[1], "another version is not silently substituted");
    assert.equal(shownLiveRun(runs, "missing@1", "web-other"), null);
  });

  test("an explicitly selected retained Live run works without research, with no unchosen global fallback", () => {
    assert.equal(shownLiveRun(runs, null, "web-other"), runs[2]);
    assert.equal(shownLiveRun(runs, null), null);
    assert.equal(shownLiveRun(runs, null, "not-read"), null);
    assert.equal(shownLiveRun([], null, "web-other"), null);
  });
}

// The figures the user judges a strategy by: target verdicts (model/semantics.ts), the Profit and loss
// bridge (model/bridge.ts) and a paper run's drawdown now (model/account.ts).
{
  const load = loader();
  const { verdict, decisionNote } = await load.namespace("model/semantics.ts");
  const { bridge } = await load.namespace("model/bridge.ts");
  const { drawdownNow } = await load.namespace("model/account.ts");

  test("a reading meets a minimum annual return at or above it and a maximum drawdown at or below it", () => {
    const targets = { annual_return: 0.2, max_drawdown: 0.2 };
    assert.deepEqual(verdict({ annual_return: 0.25, max_drawdown: 0.15 }, targets), { ret: true, dd: true });
    assert.deepEqual(verdict({ annual_return: 0.1, max_drawdown: 0.3 }, targets), { ret: false, dd: false });
    assert.deepEqual(verdict({ annual_return: 0.2, max_drawdown: 0.2 }, targets), { ret: true, dd: true });
    assert.deepEqual(verdict({ annual_return: null, max_drawdown: 0.1 }, null), { ret: null, dd: null });
  });

  test("a decision's note drops only an opening that repeats the decision's name", () => {
    assert.equal(decisionNote("approach_change", "The bottleneck is costs; trend filter ranked first."),
                 "The bottleneck is costs; trend filter ranked first.");
    assert.equal(decisionNote("approach_change", " Change of approach. Trend filter. "), "Trend filter.");
    assert.equal(decisionNote("line_decision", "Line decision."), null);
    assert.equal(decisionNote("line_decision", null), null);
  });

  test("the bridge takes fees off the gross: gross plus its costs is the net", () => {
    const account = { gross: 50, net: 41, open: 0, fees: 5, funding: -4 };
    const b = bridge(account, [{ symbol: "BTCUSDT", pnl: 45, gross: 50 }]);
    assert.deepEqual(b.costs.map((s) => [s.key, s.value]), [["funding", -4], ["fees", -5]]);
    assert.equal(b.gross + b.costs.reduce((sum, s) => sum + s.value, 0), b.net);
  });

  test("drawdown now is how far the last equity is below its highest point", () => {
    assert.equal(drawdownNow(1000, [[1, 1200], [2, 900]]), 0.25);
    assert.equal(drawdownNow(1000, [[1, 750]]), 0.25);
    assert.equal(drawdownNow(1000, []), null);
  });
}

// Whether an ended paper run can still resume and whether a running one survives an interruption
// (model/recovery.ts): a Resume shown for a run that can only be refused tells the operator the wrong thing.
{
  const recovery = await loader().namespace("model/recovery.ts"), { unresumable, heldOnInterruption } = recovery;
  const { paperIssues } = await loader().namespace("model/runSnapshot.ts");
  const refused = (message, code = "PAPER_RECOVERY_UNAVAILABLE") => ({ state: "ended", recovery: { code, message } });

  test("a resume refused for what stays (no checkpoint, a changed input) cannot pass; one refused for what passes can", () => {
    assert.equal(unresumable(refused("no complete native checkpoint; the existing run is retained")), true);
    assert.equal(unresumable(refused("the run's original strategy input has changed")), true);
    assert.equal(unresumable(refused("another run of this source is running")), false);
    assert.equal(unresumable(refused("this source reached 3 recovery attempts per hour")), false);
    assert.equal(unresumable(refused("another Paper lifecycle operation is still in progress", "PAPER_LIFECYCLE_BUSY")), false);
    assert.equal(unresumable(refused("docker-api unavailable", "PAPER_FAILED")), false, "another failure may pass on a retry");
    assert.equal(unresumable({ state: "ended" }), false, "no refusal yet");
  });

  test("only a running run whose source is read as not declaring recovery is marked", () => {
    assert.equal(heldOnInterruption({ state: "running", recovery_declared: false }), true);
    assert.equal(heldOnInterruption({ state: "running", recovery_declared: true }), false);
    assert.equal(heldOnInterruption({ state: "running", recovery_declared: null }), false, "unknown is not said");
    assert.equal(heldOnInterruption({ state: "ended", recovery_declared: false }), false);
    const readings = { protection_gaps: 0, missing_bars: 0, late_bars: 0, exceptions: 0 };
    assert.deepEqual(paperIssues({ state: "running", recovery_declared: false, readings }), [{ text: "Held on restart", tone: "misses" }]);
  });

  test("a held run with a position no working stop protects is marked first in the fail tone (user 2026-11-17)", () => {
    const { unprotected, unprotectedText } = recovery;
    const readings = { protection_gaps: 1, missing_bars: 0, late_bars: 0, exceptions: 0 };
    const held = { state: "running", recovery_declared: false, readings, held_since: 1,
      unprotected: [{ position_id: "P-1", instrument_id: "BTCUSDT-PERP.BINANCE", since_ns: 1 }] };
    assert.deepEqual(unprotected(held), ["P-1"]);
    assert.match(unprotectedText(unprotected(held)), /no working stop protects P-1/);
    assert.deepEqual(paperIssues(held), [{ text: "Unprotected position", tone: "fail" }, { text: "1 protection gap", tone: "fail" },
      { text: "Held on restart", tone: "misses" }]);
    assert.deepEqual(unprotected({ state: "running", readings }), [], "a listing without the fact marks nothing");
  });

  test("a run Gate B diverged on, or could not compare twice in a row, is marked; one try failed is not", () => {
    const readings = { protection_gaps: 0, missing_bars: 0, late_bars: 0, exceptions: 0 };
    const run = (parity) => ({ state: "running", readings, parity });
    assert.deepEqual(paperIssues(run({ state: "diverged", reason: "x" })), [{ text: "Diverges from replay", tone: "fail" }]);
    assert.deepEqual(paperIssues(run({ state: "failed", failures: 27, reason: "SOURCE_UNREACHABLE: HTTP 403" })),
      [{ text: "Not compared with replay", tone: "misses" }], "the 2026-12-12 workstation reading: no notice is sent there");
    assert.deepEqual(paperIssues(run({ state: "waiting", failures: 1 })), [{ text: "Not compared with replay", tone: "misses" }]);
    assert.deepEqual(paperIssues(run({ state: "comparing", failures: 27 })), [{ text: "Not compared with replay", tone: "misses" }],
      "a retry under way keeps the mark");
    assert.deepEqual(paperIssues(run({ state: "comparing", failures: 0 })), []);
    assert.deepEqual(paperIssues(run({ state: "failed", failures: 1 })), [], "a retry may still pass");
    assert.deepEqual(paperIssues(run({ state: "agrees", failures: 0 })), []);
  });
}

// How the About panel names what `/api/about` and the paper daemon answer (model/about.ts).
{
  const { ledgerGap, paperLine, placeOf, publicCopyFault, releaseBehind, runtimeDigest } = await namespace("model/about.ts", { sources: [], packages: [] });

  test("a DoltHub remote is named by its repository and links to its page; another stays as it is", () => {
    assert.deepEqual(placeOf("https://doltremoteapi.dolthub.com/owner/ledger"),
      { name: "owner/ledger", href: "https://www.dolthub.com/repositories/owner/ledger" });
    assert.deepEqual(placeOf("file:///data/backups/ledger"), { name: "file:///data/backups/ledger", href: null });
  });

  test("the ledger's line says why it has no place: a refusal, not readable, or published nowhere", () => {
    const ledger = (fields) => ({ build: "b", ledger: { running: true, remote: "r", unpublished: false, commit: "c", ...fields } });
    assert.equal(ledgerGap(ledger({})), null);
    assert.equal(ledgerGap(ledger({ remote: null })), "Not published");
    assert.equal(ledgerGap(ledger({ running: false, remote: null })), "Not readable");
    assert.equal(ledgerGap({ build: "b", ledger: null, refusal: { code: "LEDGER_UNKNOWN" } }), "LEDGER_UNKNOWN");
  });

  test("the public copy is a fault when changed elsewhere or behind past what publishing takes, not while a write publishes", () => {
    const copy = (fields) => publicCopyFault({ build: "b", ledger: { running: true, remote: "r", commit: "c", unpublished: true, behind_seconds: 0, diverged: false, ...fields } });
    assert.equal(copy({ unpublished: false, behind_seconds: null }), null);
    assert.equal(copy({ behind_seconds: 899 }), null);
    assert.equal(copy({ behind_seconds: 900 }).short, "Public copy: behind 15 min");
    assert.equal(copy({ behind_seconds: 7200 }).short, "Public copy: behind 2 h");
    assert.equal(copy({ behind_seconds: 172800 }).short, "Public copy: behind 2 d");
    assert.equal(copy({ behind_seconds: null }).short, "Public copy: behind", "origin holds no branch: no age to name");
    assert.equal(copy({ behind_seconds: null, diverged: true }).short, "Public copy: changed elsewhere");
    assert.match(copy({ behind_seconds: null, diverged: true }).long, /until you decide/);
  });

  test("the paper line gives the daemon's memory budget and the image its digest's start", () => {
    assert.equal(paperLine({ memory_budget: 3072, runtime: null }), "Runs reserve up to 3.0 GiB");
    assert.equal(runtimeDigest(`ghcr.io/x/runtime@sha256:${"ab".repeat(32)}`), "sha256:abababab");
    assert.equal(runtimeDigest("local-tag"), "local-tag");
  });

  test("a deployment is behind only when a newer version is released, compared part by part", () => {
    const at = (version, released) => ({ build: "b", ledger: null, version, released });
    assert.equal(releaseBehind(at("0.4.1", "0.4.3")).short, "Behind v0.4.3");
    assert.equal(releaseBehind(at("0.4.9", "0.4.10")).short, "Behind v0.4.10");
    assert.equal(releaseBehind(at("0.4.3", "0.4.3")), null);
    assert.equal(releaseBehind(at("0.10.0", "0.9.9")), null);
    assert.equal(releaseBehind(at("0.4.3", null)), null);
    assert.equal(releaseBehind(at(null, "0.4.3")), null);
  });
}
