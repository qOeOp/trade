import assert from "node:assert/strict";
import { test } from "node:test";
import { namespace } from "./load.mjs";

const { liveRunPresentation, liveHomePresentation, liveSourcePresentation, liveEvidencePresentation } = await namespace("model/liveTradingMap.ts", { sources: ["model/liveLaunchText", "lib/liveRefusals", "model/liveHeld", "lib/place"], packages: [] });
const { heldGap, heldGapText, heldGapLine } = await namespace("model/liveHeld.ts", { sources: ["lib/place"], packages: [] });
const run = () => ({
  run_id: "run-fixture", source: { source_sha256: "actual", entry_class: "Actual" }, candidate: { strategy_id: "retest", revision: "1" },
  runtime: { digest: "sha256:fixture" }, symbols: null,
  config: { environment: "live", drawdown_brake: "0.150000000000000001", duration_seconds: "8100", leverage: "3" },
  host: { state: "running", mode: "run", account_owned: null, exit_code: null }, stop_requested: false,
  terminal: { event: "clean_stop", observed_ns: "1000000000000000001", source_failed: true },
  custody: { released: false, release_reason: null, archived: null }, account: null,
  orders: null, positions: [], evidence: [{ source: "native", observed_ns: null, read_ns: "1000000000000000002", complete: false, state: "invalid" }], complete: false,
});

test("the launch page's candidate keeps Live's read, or why there is none, and its evidence exactly", () => {
  const read = { candidate: "retest@1", research_at: "head", source_sha256: "actual", entry_class: "Actual", last_symbols: ["BTCUSDT"], last_leverage: "5", pool: true, outside: ["OLDUSDT"], not_trading: { MOVRUSDT: "SETTLING" } };
  const evidence = liveEvidencePresentation({ state: "found", tolerance: "0.1", research_at: "head",
    replays: [{ trial_id: 7, starting_balance_usdt: "95.000000000000000001" }] });
  assert.deepEqual(evidence, { state: "found", tolerance: "0.1", replays: [{ trialId: 7, balance: "95.000000000000000001" }], wallet: [], walletRefusal: null });
  // The control's replays from a wallet (live/wallet_replay.py): the audit's problem codes and the headline it read.
  const replayed = liveEvidencePresentation({ state: "missing", tolerance: "0.1", research_at: "head", replays: [], wallet_replays: [
    { trial_id: 7, starting_balance_usdt: "250", state: "invalid", problems: [{ code: "AUDIT_FAILED" }], reason: null, headline: null },
    { trial_id: 7, starting_balance_usdt: "260", state: "passed", problems: [], reason: null, headline: { annual_return: 0.2, mark_max_drawdown: 0.1 } }] }, "LIVE_REPLAY_BUSY");
  assert.deepEqual(replayed.wallet.map((item) => [item.state, item.problems, item.annualReturn, item.maxDrawdown]),
    [["invalid", ["AUDIT_FAILED"], null, null], ["passed", [], 0.2, 0.1]]);
  assert.equal(replayed.walletRefusal, "LIVE_REPLAY_BUSY");
  assert.deepEqual(liveSourcePresentation("retest@1", read, evidence),
    { candidate: "retest@1", read: "found", sourceHash: "actual", entryClass: "Actual", lastSymbols: ["BTCUSDT"], lastLeverage: "5", pool: true, outside: ["OLDUSDT"], stopped: ["MOVRUSDT"], evidence });
  for (const state of ["reading", "absent", "unknown"]) assert.deepEqual(liveSourcePresentation("retest@1", state, evidence),
    { candidate: "retest@1", read: state, sourceHash: null, entryClass: null, lastSymbols: null, lastLeverage: null, pool: false, outside: null, stopped: null, evidence: null });
  assert.equal("purpose" in liveRunPresentation(run()), false, "a run has no purpose: the operator source catalog is gone");
});

test("native terminal, unknown account, released custody and decimal declarations remain independent", () => {
  const mapped = liveRunPresentation(run());
  assert.equal(mapped.account.length, 0);
  assert.equal(mapped.symbols, null);
  assert.equal(mapped.orders, null);
  assert.equal(mapped.positions.length, 0);
  assert.equal(mapped.config[0].value, "0.150000000000000001");
  assert.equal(mapped.host.find((v) => v.label === "Account custody held").value, null);
  assert.equal(mapped.ending.find((v) => v.label === "Custody released").value, "No");
  assert.equal(mapped.execution.find((v) => v.label === "Source failed").value, "Yes");
  assert.equal(mapped.evidence[0].readNs, "1000000000000000002");
  assert.equal(mapped.evidence[0].complete, false);
});

test("venue-flat terminal and custody retain their identity without inventing native fills or source success", () => {
  const native = run();
  native.host = { state: "venue_flat", mode: "reconcile", account_owned: false, exit_code: 0 };
  native.terminal = { ...native.terminal, event: "venue_flat", source_failed: null };
  native.custody = { released: true, release_reason: "venue_flat", archived: true };
  const mapped = liveRunPresentation(native);
  assert.equal(mapped.host.find((v) => v.label === "State").value, "venue_flat");
  assert.equal(mapped.execution.find((v) => v.label === "Native terminal").value, "venue_flat");
  assert.equal(mapped.execution.find((v) => v.label === "Source failed").value, null);
  assert.equal(mapped.ending.find((v) => v.label === "Release reason").value, "venue_flat");
  assert.equal(mapped.orders, null);
  assert.deepEqual(mapped.positions, []);
  assert.deepEqual(mapped.account, []);
});

test("fill events stay events and never become total fill status or aggregated positions", () => {
  const native = run();
  native.orders = [{ event_type: "OrderFilled", last_qty: "0.001000000000000001", last_px: "72000.1", event_ref: { source: "native", cursor: "n:2" }, observed_ns: null }];
  const mapped = liveRunPresentation(native);
  assert.equal(mapped.orders, native.orders);
  assert.equal(mapped.orders[0].event_type, "OrderFilled");
  assert.equal(mapped.orders[0].status, undefined);
  assert.equal(mapped.positions.length, 0);
});

test("credential metadata and a failed research review do not become successful validation", () => {
  const native = run(), home = {
    availability: "ready", write_enabled: true, write_reason: null, runs: [native],
    credentials: { live: [{ credential_ref: "ref", observed_ns: "1000000000000000001", selected: false, removed: true, available: false, referenced_runs: [native.run_id] }], demo: [] },
    defaults: { environment: "live", drawdown_brake: "0.15", duration_seconds: 8100, leverage: "3" }, notify: { configured: false, last_sent_ns: null, last_error: null, dropped: 0 },
  };
  const mapped = liveHomePresentation(home, new Map([[native.run_id, { ...native, review_error: { code: "LIVE_REVIEW_UNAVAILABLE" } }]]));
  assert.equal(mapped.credentials.live[0].removed, true);
  assert.equal(mapped.credentials.live[0].savedAt, "1000000000000000001");
  assert.equal(mapped.runs[0].review, null);
  assert.equal(mapped.runs[0].reviewError, "LIVE_REVIEW_UNAVAILABLE");
  assert.deepEqual(mapped.planFields.at(-1), { id: "leverage", label: "Leverage", value: "3" });
  assert.deepEqual(mapped.runs[0].config.at(-2), { label: "Leverage", value: "3" });
  assert.deepEqual(mapped.runs[0].config.at(-1), { label: "Environment", value: "Live (real account)" });
  const demo = liveHomePresentation({ ...home, runs: [{ ...run(), config: { ...native.config, environment: "demo" } }] }, new Map()).runs[0];
  assert.equal(demo.environment, "demo");
  assert.deepEqual(demo.config.at(-1), { label: "Environment", value: "Demo (Binance Demo Trading)" });
});

test("a run is marked at its own environment's venue, only for its contracts", () => {
  const home = { availability: "ready", write_enabled: true, write_reason: null, credentials: { live: [], demo: [] },
    defaults: { environment: "live", drawdown_brake: "0.15", duration_seconds: null, leverage: "3" }, notify: { configured: false, last_sent_ns: null, last_error: null, dropped: 0 },
    runs: [{ ...run(), symbols: ["BTCUSDT"], config: { ...run().config, environment: "demo" } }],
    marks: { live: { BTCUSDT: { mark: "75000", observed_ns: "1" } }, demo: { BTCUSDT: { mark: "74000.5", observed_ns: "1" }, ETHUSDT: { mark: "2000", observed_ns: "1" } } } };
  assert.deepEqual(liveHomePresentation(home, new Map()).runs[0].marks, { BTCUSDT: 74000.5 });
  assert.deepEqual(liveHomePresentation({ ...home, marks: undefined }, new Map()).runs[0].marks, {}, "no marks: none shown");
});


test("an account check is derived only from the preflight process exit, never an effect receipt", () => {
  const native = run();
  for (const [mode, state, exit_code, expected] of [
    ["preflight", "running", null, "running"], ["preflight", "preflight_complete", 0, "passed"],
    ["preflight", "preflight_complete", null, "unknown"], ["preflight", "preflight_complete", 1, "unknown"],
    ["preflight", "preflight_failed", 1, "failed"], ["run", "preflight_complete", 0, null],
  ]) {
    native.host = { ...native.host, mode, state, exit_code };
    assert.equal(liveRunPresentation(native).accountCheck?.state ?? null, expected);
  }
  native.host = { ...native.host, mode: "preflight", state: "preflight_failed", exit_code: 2, refusal: "LIVE_CLOCK" };
  assert.equal(liveRunPresentation(native).accountCheck?.code, "LIVE_CLOCK");
});

test("a run is ended only in the host's ended states; an unresolved or unreported run can still be stopped", () => {
  const native = run();
  for (const [state, ended] of [["clean_stopped", true], ["reconciled_flat", true], ["venue_flat", true], ["not_armed", true],
    ["preflight_complete", true], ["preflight_failed", true], ["running", false], ["prepared", false], ["unresolved", false], [null, false]]) {
    native.host = { ...native.host, state };
    assert.equal(liveRunPresentation(native).ended, ended, String(state));
  }
});

test("minute results become the account on the equity the run armed with, unknowns kept, and nothing without them", () => {
  const results = [["60000000000", "-2.5"], ["120000000000", null], ["180000000000", "1.25"]];
  const brake = { start: "100", peak: "104", fired: null };
  assert.deepEqual(liveRunPresentation({ ...run(), brake, minute_results: results }).equity,
    { budget: 100, minutes: [[60, 97.5], [120, null], [180, 101.25]] });
  assert.equal(liveRunPresentation(run()).equity, null, "no minute results, no chart");
  assert.equal(liveRunPresentation({ ...run(), brake: { ...brake, start: null }, minute_results: results }).equity, null);
  assert.deepEqual(liveHomePresentation({ availability: "ready", write_enabled: true, write_reason: null,
    credentials: { live: [], demo: [] }, runs: [], defaults: { environment: "live", drawdown_brake: "0.15", duration_seconds: null, leverage: "3" }, notify: { configured: false, last_sent_ns: null, last_error: null, dropped: 0 } }, new Map()).planFields.slice(0, 2),
    [{ id: "drawdown_brake", label: "Drawdown brake", value: "15" }, { id: "duration_seconds", label: "Duration (seconds)", value: "" }],
    "the brake is typed as a percentage; no duration is an empty field");
});

test("notification status maps without any secret", () => {
  const home = { availability: "ready", write_enabled: true, write_reason: null, credentials: { live: [], demo: [] }, runs: [],
    defaults: { environment: "live", drawdown_brake: "0.15", duration_seconds: 8100, leverage: "3" }, notify: { configured: false, last_sent_ns: null, last_error: null, dropped: 0 } };
  const notify = { configured: true, last_sent_ns: "1794000000000000000", last_error: { code: "http_4xx", at_ns: "1794000060000000000" }, dropped: 1 };
  assert.deepEqual(liveHomePresentation({ ...home, notify }, new Map()).notify,
    { configured: true, lastSentNs: "1794000000000000000", lastError: { code: "http_4xx", atNs: "1794000060000000000" }, dropped: 1 });
});

test("a start holding around an inherited position says so until a later start or the account flat", () => {
  const held = (restarts, state = "running") => liveRunPresentation({ ...run(), host: { ...run().host, state }, restarts }).heldNotice;
  // The control's words (live/views.py held_text), which Telegram sends too: the start's own, then its latest check's.
  const resuming = (ns, isHeld) => ({ event: "resuming", observed_ns: ns, held: isHeld, ...isHeld ? { text: `starts holding at ${ns}.` } : {} });
  const verdict = (ns, event = "held_covered") => ({ event, observed_ns: ns, held: null, text: `${event} at ${ns}.` });
  assert.equal(held([resuming("1", true)]), "This run starts holding at 1.");
  assert.equal(held([resuming("1", true), verdict("2"), verdict("3", "held_uncovered")]), "This run held_uncovered at 3.");
  assert.equal(held([resuming("1", true), verdict("2", "held_uncovered"), verdict("3")]), "This run held_covered at 3.");
  assert.equal(held([resuming("1", true), verdict("2"), resuming("3", true)]), "This run starts holding at 3.", "a later start has not checked yet");
  assert.equal(held([resuming("1", true), { event: "held", observed_ns: "2", held: null }]), "This run starts holding at 1.");
  // A control of another release sends no words: the page still says that the run holds, and that nothing says its stops are there.
  const unsaid = [{ event: "resuming", observed_ns: "1", held: true }, { event: "held_covered", observed_ns: "2", held: null, holding: 1 }];
  for (const rows of [unsaid.slice(0, 1), unsaid])
    assert.match(held(rows), /^This run holds a position or open orders it inherited\. Its control .* sends no words for what it found: check the position and its stop at Binance now\.$/);
  assert.equal(held([resuming("1", true), { event: "venue_flat_while_held", observed_ns: "2", held: null }]), null);
  assert.equal(held([resuming("1", true), resuming("3", false)]), null);
  assert.equal(held([resuming("1", true)], "clean_stopped"), null);
  assert.equal(held(undefined), null, "restarts unknown");
});

test("a running run's entries are closed until its latest start warms up, then for each reason the gate gave since", () => {
  const entries = (restarts, gate = [], state = "running") => liveRunPresentation({ ...run(), host: { ...run().host, state }, restarts, gate }).entries;
  const restart = (ns, event, held = null) => ({ event, observed_ns: ns, held });
  const gate = (ns, event, reasons) => ({ event, observed_ns: ns, reasons, socket: null, status: null });
  assert.deepEqual(entries([]), { open: false, text: "Closed · warming up" });
  assert.deepEqual(entries([restart("1", "warmup")]), { open: true, text: "Open" });
  assert.deepEqual(entries([restart("1", "warmup")], [gate("2", "entries_closed", ["disconnected"]), gate("3", "entries_closed", ["bars_missing"])]),
    { open: false, text: "Closed · connection lost, a bar is missing" });
  assert.deepEqual(entries([restart("1", "warmup")], [gate("2", "entries_closed", ["bars_missing"]), gate("3", "entries_closed", ["foreign"]), gate("4", "foreign_gone", ["bars_missing"])]),
    { open: false, text: "Closed · a bar is missing" });
  assert.deepEqual(entries([restart("1", "warmup")], [gate("2", "entries_closed", ["foreign"]), gate("3", "foreign_gone", ["unverified"])]),
    { open: false, text: "Closed · checking the account with Binance" });
  // A contract that does not trade closes entries on itself alone, and no reopening of the run's opens it (#6774).
  const halts = (halted, rows = [], symbols = ["BTCUSDT", "ETHUSDT"]) => liveRunPresentation({ ...run(), symbols, halted,
    host: { ...run().host, state: "running" }, restarts: [restart("1", "warmup")],
    gate: [{ ...gate("2", "entries_closed", ["contract_status"]), symbol: "ETHUSDT", status: "SETTLING" }, ...rows] }).entries;
  const eth = { symbol: "ETHUSDT", status: "SETTLING" }, btc = { symbol: "BTCUSDT", status: null };
  assert.deepEqual(halts([eth]), { open: true, text: "Open · not on ETHUSDT (SETTLING)" });
  assert.deepEqual(halts([eth], [gate("3", "entries_closed", ["disconnected"]), gate("4", "entries_opened", ["disconnected"])]),
    { open: true, text: "Open · not on ETHUSDT (SETTLING)" });
  assert.deepEqual(halts([eth], [gate("3", "entries_closed", ["disconnected"])]), { open: false, text: "Closed · connection lost" });
  assert.deepEqual(halts([btc, eth]), { open: false, text: "Closed · contract not trading: BTCUSDT, ETHUSDT (SETTLING)" });
  assert.deepEqual(halts([eth], [], ["ETHUSDT"]), { open: false, text: "Closed · contract not trading: ETHUSDT (SETTLING)" });
  // trading again, it waits for the account check that follows
  assert.deepEqual(halts([], [gate("3", "entries_checking", ["unverified"])]), { open: false, text: "Closed · checking the account with Binance" });
  assert.deepEqual(halts([], [gate("3", "entries_checking", ["unverified"]), gate("4", "entries_opened", ["unverified"])]), { open: true, text: "Open" });
  assert.deepEqual(entries([restart("1", "warmup")], [gate("2", "entries_closed", ["disconnected"]), gate("3", "entries_opened", ["disconnected"])]),
    { open: true, text: "Open" });
  // a missing bar ends the start; the next one warms up again and trades
  const rewarm = [restart("1", "warmup"), restart("3", "rewarming"), restart("4", "resuming", false)];
  assert.deepEqual(entries(rewarm, [gate("2", "entries_closed", ["bars_missing"])]), { open: false, text: "Closed · warming up" });
  assert.deepEqual(entries([...rewarm, restart("5", "warmup")], [gate("2", "entries_closed", ["bars_missing"])]), { open: true, text: "Open" });
  assert.deepEqual(entries([restart("1", "resuming", true)]), { open: false, text: "Closed · inherited position" });
  assert.deepEqual(entries([restart("1", "warmup"), restart("2", "finishing", true)]), { open: false, text: "Closed · finishing its stop" });
  assert.equal(entries([restart("1", "warmup")], [], "clean_stopped"), null);
  assert.equal(entries(null), null, "restarts unknown: unknown, not closed");
});

test("the latest comparison and the continuous facts read the control's records as they are", () => {
  const mapped = (compare, extra = {}) => liveRunPresentation({ ...run(), compare, ...extra });
  assert.deepEqual(mapped({ day: "2026-11-12", state: "done", unexplained_count: 0, measures: { groups: 9 } }).compared,
    { day: "2026-11-12", text: "0 of 9 unexplained", attention: false });
  assert.deepEqual(mapped({ day: "2026-11-12", state: "done", unexplained_count: 2, measures: { groups: 9 } }).compared,
    { day: "2026-11-12", text: "2 of 9 unexplained", attention: true });
  assert.deepEqual(mapped({ day: "2026-11-12", state: "done", unexplained_count: 1, measures: { groups: 9 } }).compared,
    { day: "2026-11-12", text: "1 of 9 unexplained", attention: true }, "one unexplained decision needs attention");
  // One failed day is not yet a mark; two running is (live/notify.py: "failing two days running").
  assert.deepEqual(mapped({ day: "2026-11-12", state: "failed", code: "LIVE_COMPARE_EMPTY", failures: 1 }).compared,
    { day: "2026-11-12", text: "failed (LIVE_COMPARE_EMPTY)", attention: false });
  assert.deepEqual(mapped({ day: "2026-11-12", state: "failed", code: "LIVE_COMPARE_EMPTY", failures: 2 }).compared,
    { day: "2026-11-12", text: "failed (LIVE_COMPARE_EMPTY), 2 days running", attention: true });
  assert.equal(mapped({ day: "2026-11-12", state: "waiting" }).compared.text, "waiting for the market");
  assert.equal(mapped(undefined).compared, null);
  const facts = mapped(undefined, { restarts: [{ event: "warmup", observed_ns: "10", held: null }, { event: "warmup", observed_ns: "30", held: null }],
    gate: [{ event: "entries_opened", observed_ns: "20", reasons: ["disconnected", "unverified"], socket: null }] }).continuity;
  assert.deepEqual(facts.map((item) => [item.label, item.value, item.format ?? null, item.attention ?? false]), [["Trading for", "10", "since", false],
    ["Latest warm-up", "30", "nanoseconds", false], ["Entries", "Open", null, false], ["Last reconnect", "20", "nanoseconds", false], ["Replay", null, null, false]]);
  const over = mapped(undefined, { host: { state: "clean_stopped", mode: "run" }, restarts: [{ event: "warmup", observed_ns: "10", held: null }] }).continuity[0];
  assert.deepEqual([over.label, over.value, over.format], ["Trading from", "10", "nanoseconds"], "an ended run's time does not go on growing");
  const closed = mapped({ day: "2026-11-12", state: "done", unexplained_count: 2, measures: { groups: 9 } }, { restarts: [] }).continuity;
  assert.deepEqual(closed.filter((item) => item.attention).map((item) => [item.label, item.value]),
    [["Entries", "Closed · warming up"], ["Replay", "2026-11-12 · 2 of 9 unexplained"]]);
  const key = (rows) => mapped(undefined, { key_checks: rows }).continuity.find((item) => item.label === "API key");
  const check = (event, ns, code = null) => ({ event, code, observed_ns: ns });
  assert.deepEqual(key([check("key_check_failed", "1", "LIVE_KEY_WITHDRAWAL")]), { label: "API key",
    value: "This API key allows withdrawals. Turn that off at Binance, or save a key without it.", attention: true });
  assert.equal(key([check("key_check_failed", "1", "LIVE_KEY_WITHDRAWAL"), check("key_check_passed", "2")]), undefined, "a later pass clears it");
  assert.equal(key(null), undefined);
  assert.deepEqual(liveRunPresentation({ ...run(), host: { ...run().host, mode: "preflight" } }).continuity, []);
});

test("a held start whose check did not pass is told apart by word and hue; one whose stops are all in place is not", () => {
  const alert = (restarts, state = "running") => liveRunPresentation({ ...run(), host: { ...run().host, state }, restarts }).heldAlert;
  const resuming = (ns) => ({ event: "resuming", observed_ns: ns, held: true });
  const verdict = (ns, event, fields = {}) => ({ event, observed_ns: ns, held: null, holding: 1, uncovered: [], entries: 0, entries_kept: false, unreadable: false, text: "has a position with NO STOP at Binance.", ...fields });
  const bare = { symbol: "BTCUSDT", side: "LONG", position: "0.002", stops: "0" };
  assert.equal(alert([resuming("1")]), null, "before the first check there is nothing to say");
  assert.equal(alert([resuming("1"), verdict("2", "held_covered")]), null, "stops in place keeps its look");
  assert.equal(alert([resuming("1"), verdict("2", "held_covered", { holding: 0 })]), null);
  const noStop = alert([resuming("1"), verdict("2", "held_uncovered", { uncovered: [bare] })]);
  assert.deepEqual([noStop.word, noStop.tone], ["Holding, no stop", "fail"]);
  assert.equal(noStop.body, "has a position with NO STOP at Binance.", "the control's sentence");
  const unsaid = alert([resuming("1"), verdict("2", "held_uncovered", { uncovered: [bare], text: undefined })]);
  assert.deepEqual([unsaid.word, unsaid.tone, unsaid.gaps], ["Holding, no stop", "fail", [bare]], "a control of another release: the gap shows");
  assert.match(unsaid.body, /^holds a position .* check the position and its stop at Binance now\.$/);
  // The contract and side short of stops, for the page to mark on that contract, with the sizes compared.
  assert.deepEqual(noStop.gaps, [bare]);
  assert.deepEqual([heldGap(noStop, "BTCUSDT", true), heldGap(noStop, "BTCUSDT", false), heldGap(noStop, "ETHUSDT", true), heldGap(null, "BTCUSDT", true)], [bare, null, null, null]);
  assert.equal(heldGapText(bare), "BTCUSDT LONG 0.002 · stops 0");
  assert.equal(heldGapLine(bare), "No stop at Binance · position 0.002, stops 0");
  assert.equal(noStop.note, null);
  assert.deepEqual(alert([resuming("1"), verdict("2", "held_uncovered", { uncovered: [bare], entries: 1, entries_kept: true })]).word, "Holding, no stop", "the worse of two");
  const kept = alert([resuming("1"), verdict("2", "held_uncovered", { entries: 1, entries_kept: true })]);
  assert.deepEqual([kept.word, kept.tone], ["Holding, entry not cancelled", "fail"]);
  assert.deepEqual([kept.gaps, kept.note], [[], "1 inherited entry order(s) not cancelled"]);
  const cancelling = alert([resuming("1"), verdict("2", "held_uncovered", { entries: 2 })]);
  assert.deepEqual([cancelling.word, cancelling.tone], ["Holding, cancelling entries", "misses"], "the run is cancelling them itself");
  assert.equal(cancelling.note, "cancelling 2 inherited entry order(s)");
  const unreadable = alert([resuming("1"), verdict("2", "held_uncovered", { unreadable: true, holding: null })]);
  assert.deepEqual([unreadable.word, unreadable.tone], ["Holding, unverified", "fail"]);
  assert.deepEqual([unreadable.gaps, unreadable.note], [[], "no readable answer from Binance"]);
  assert.equal(alert([resuming("1"), verdict("2", "held_uncovered")]).word, "Holding, unverified", "a check that names nothing short is no pass");
  assert.equal(alert([resuming("1"), verdict("2", "held_uncovered", { uncovered: [bare] }), verdict("3", "held_covered")]), null, "a later pass clears it");
  assert.equal(alert([resuming("1"), verdict("2", "held_uncovered", { uncovered: [bare] }), resuming("3")]), null, "a later start has not checked yet");
  assert.equal(alert([resuming("1"), verdict("2", "held_uncovered", { uncovered: [bare] })], "clean_stopped"), null, "an ended run");
  assert.equal(alert([resuming("1"), verdict("2", "held_uncovered", { uncovered: [bare] }), { event: "venue_flat_while_held", observed_ns: "3", held: null }]), null);
  assert.equal(alert(undefined), null);
});
