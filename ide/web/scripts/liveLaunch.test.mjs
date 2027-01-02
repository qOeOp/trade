// The Live launch page: its rows (model/liveLaunch.ts) and its start, armed by one click and sent by a second.
import assert from "node:assert/strict";
import { test } from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { hooks, walk } from "./harness.mjs";
import { namespace } from "./load.mjs";

const model = await namespace("model/liveLaunch.ts", { sources: ["lib/format", "lib/time", "model/launchContracts", "model/liveLaunchRows", "model/liveLaunchText", "lib/liveRefusals", "model/liveSettings", "model/liveTrading", "lib/place"], packages: [] });
const HASH = "c".repeat(64);
const fields = [{ id: "drawdown_brake", label: "Drawdown brake", value: "15" },
  { id: "duration_seconds", label: "Duration (seconds)", value: "8100" }, { id: "leverage", label: "Leverage", value: "3" }];
// A prepared run's settings as the server reports them: the brake as a fraction.
const config = [{ label: "Drawdown brake", value: "0.15" }, { label: "Duration (seconds)", value: "8100" }, { label: "Leverage", value: "3" }];
const found = { state: "found", replays: [{ trialId: 12, balance: "95" }], tolerance: "0.1" };
// The selected version as the Live control read it: found at the research head, its last research replay on BTCUSDT.
const reconciled = { state: "reconciled", paperId: 7, reasons: [] };
const passed = { state: "passed", line: "rsi", judgedOn: "holdout", missing: [] };
const source = (evidence, over = {}) => ({ candidate: "rsi@4", read: "found", sourceHash: HASH, entryClass: "Rsi", lastSymbols: ["BTCUSDT"], evidence, paper: reconciled, history: passed, ...over });
const key = { ref: "abcdef0123456789", savedAt: null, selected: true, available: true, runIds: [] };
const view = (over = {}) => ({ availability: "ready", notice: null, reason: null, credentials: { live: [key], demo: [] },
  planFields: fields, runs: [], requests: [], notify: { configured: true, lastSentNs: null, lastError: null, dropped: 0 }, ...over });
const checked = (over = {}) => ({ environment: "live", id: "web-check", candidate: "rsi@4", symbols: ["BTCUSDT"], sourceHash: HASH, config, brake: { ratio: 0.15, start: null, peak: null }, host: [], running: false, ended: true,
  hostState: "preflight_complete", accountOwned: false, accountCheck: { state: "passed", readAt: null },
  venue: { canTrade: true, hedgeMode: true, multiAssets: true, wallet: "100", available: "98" }, ...over });
const columns = (v, c = null, extra = {}) => model.launchColumns({ view: v, source: source(found), edits: {}, checked: c, reading: null, environment: "live", ...extra });
const row = (cols, id) => cols.flatMap((column) => column.rows).find((item) => item.id === id);

test("with every row passing start opens; the contracts, leverage, brake and duration are the user's to change", () => {
  const cols = columns(view(), checked());
  assert.deepEqual(cols.map((column) => column.title), ["Strategy", "Account", "Limits & start"]);
  assert.equal(model.ready(cols), true);
  assert.deepEqual(cols.flatMap((column) => column.rows).filter((item) => item.editable).map((item) => item.id),
    ["contracts", "leverage", "drawdown_brake", "duration_seconds"]);
  assert.ok(cols.flatMap((column) => column.rows).every((item) => item.editable || item.source), "every shown row says where its value comes from");
  assert.equal(row(cols, "candidate").value, "rsi@4");
  assert.equal(row(cols, "candidate").source, "The version selected");
  assert.equal(row(cols, "contracts").source, "Last research replay of this candidate");
  assert.equal(row(cols, "duration_seconds").source, "", "a value the user types here needs no source line");
  assert.equal(row(cols, "duration_seconds").reason, null);
});

test("the duration reads in years, months, days and hours, exactly, with no upper limit", () => {
  assert.equal(model.spanText("8100"), "2 h 15 min");
  assert.equal(model.spanText("3630"), "1 h 30 s", "seconds under an hour are kept, so the shown value is the one sent");
  assert.equal(model.spanText(String(31_536_000 + 2_592_000 + 2 * 86_400)), "1 y 1 mo 2 d");
  const duration = (seconds) => row(columns(view(), checked(), { edits: { duration_seconds: seconds } }), "duration_seconds");
  for (const seconds of ["3600", "86401", String(5 * 31_536_000)]) assert.equal(duration(seconds).reason, null, seconds);
  assert.equal(duration("0").mark, "shown", "no duration: the run goes on until it is stopped");
  assert.match(duration("0").reason, /runs until you stop it/);
  assert.doesNotMatch(duration("0").reason, /IP/, "every run needs an IP-restricted key, not only one with no duration");
  assert.equal(model.ready(columns(view(), checked(), { edits: { duration_seconds: "0" } })), true);
});

test("where Live is not answering every column is still drawn, each row it holds back waiting in plain words, never a code", () => {
  const closed = view({ availability: "unavailable", reason: "LIVE_UNAVAILABLE", credentials: { live: [], demo: [] }, planFields: [], notify: null });
  const cols = columns(closed);
  assert.equal(cols.length, 3);
  assert.equal(model.ready(cols), false);
  assert.match(model.unavailableReason(closed), /Live is not answering for this IDE/);
  assert.equal(row(cols, "leverage").reason, "Waits for Live (see above).", "the reason is said once, above the columns");
  for (const id of ["candidate", "history", "contracts", "leverage", "evidence", "paper", "key", "drawdown_brake", "alone"]) {
    assert.equal(row(columns(closed, null, { source: null }), id).mark, "wait", `${id}: held back by Live, not failed`);
  }
  // An IDE with no Live (a workstation) says so, and points to the release host's IDE; its rows wait the same way.
  const absent = { ...closed, reason: "LIVE_NOT_CONFIGURED" };
  assert.match(model.unavailableReason(absent), /This IDE has no Live.*release host's IDE/);
  assert.ok(columns(absent, null, { source: null }).flatMap((column) => column.rows).every((item) => item.mark !== "fail"));
  // A row that does not depend on Live keeps its own answer: malformed contracts fail on their own words.
  const typed = row(columns(closed, null, { edits: { contracts: "BTC" } }), "contracts");
  assert.deepEqual([typed.mark, typed.reason], ["fail", "Binance USDT perpetuals such as BTCUSDT, each once."]);
  assert.doesNotMatch(JSON.stringify(cols), /LIVE_[A-Z_]+/);
  assert.match(model.checkBlocker({ view: closed, source: null }, false), /not answering/);
  assert.doesNotMatch(model.unavailableReason({ ...closed, reason: "LIVE_SOMETHING_NEW" }), /LIVE_/);
  for (const code of ["LIVE_SOURCE_MISSING", "LIVE_SYMBOLS", "LIVE_UNIVERSE", "LIVE_MARKET_TERMS", "LIVE_DOCKER_UNAVAILABLE", "LIVE_OBSERVATION_STALE"])
    assert.doesNotMatch(model.refusalText(code), /LIVE_|Live refused this step/);
  assert.equal(model.refusalText("LIVE_SOMETHING_NEW", "Live refused this request."), "Live refused this request. (LIVE_SOMETHING_NEW)");
  assert.equal(model.refusalText("EXEC_REQUEST", "The request is too large."), "The request is too large. (EXEC_REQUEST)");
  assert.equal(model.refusalText("LIVE_SOMETHING_NEW"), "Live refused this step. (LIVE_SOMETHING_NEW)");
});

test("the candidate is the selected version: none selected, one Live cannot run, or one still being read holds back the check", () => {
  const none = columns(view(), null, { source: null });
  assert.equal(row(none, "candidate").mark, "fail");
  // The Strategy count keeps the Candidate as a condition whether it is met or not (#3904).
  const counted = (cols) => cols[0].rows.filter((item) => item.required && item.mark !== "shown");
  assert.equal(counted(none).length, counted(columns(view())).length);
  assert.equal(row(columns(view()), "candidate").mark, "pass");
  assert.match(row(none, "candidate").reason, /Select a version: in the research graph, or on the release host in the toolbar's Version/);
  assert.match(model.checkBlocker({ view: view(), source: null, edits: {}, environment: "live" }, true), /Select a version/);
  const absent = source(null, { read: "absent", sourceHash: null, entryClass: null, lastSymbols: null });
  const lone = row(columns(view(), null, { source: absent }), "source");
  assert.deepEqual([lone.required, lone.mark, lone.reason], [false, "shown", null], "the source is shown only: the Candidate row holds its gate");
  assert.match(row(columns(view(), null, { source: absent }), "candidate").reason, /does not hold it, or its source does not load/);
  assert.match(model.checkBlocker({ view: view(), source: absent, edits: {}, environment: "live" }, true), /cannot run live/);
  const reading = source(null, { read: "reading", sourceHash: null, entryClass: null, lastSymbols: null });
  assert.equal(row(columns(view(), null, { source: reading }), "candidate").mark, "wait");
  assert.match(model.checkBlocker({ view: view(), source: reading, edits: {}, environment: "live" }, true), /Waiting for the candidate/);
});

test("contracts default to the last research replay's, and invalid ones hold back the check", () => {
  const two = columns(view(), checked(), { edits: { contracts: "btcusdt, ETHUSDT" } });
  assert.equal(row(two, "contracts").mark, "pass");
  assert.equal(row(two, "contracts").source, "", "chosen here, so no source line");
  assert.match(row(two, "contracts").reason, /One strategy instance on each contract/);
  assert.match(row(two, "leverage").reason, /each contract's leverage/);
  assert.deepEqual(model.launchSymbols(source(found), { contracts: "btcusdt, ETHUSDT" }), ["BTCUSDT", "ETHUSDT"]);
  assert.equal(row(columns(view()), "contracts").reason, null);
  for (const text of ["", "BTCUSDT, BTCUSDT", "BTCUSD", "BTC-USDT"]) {
    const bad = { view: view(), source: source(found), edits: { contracts: text }, checked: null, reading: null, environment: "live" };
    assert.equal(row(model.launchColumns(bad), "contracts").mark, "fail", text);
    assert.match(model.checkBlocker(bad, true), /valid contracts/, text);
  }
  const fresh = source(null, { lastSymbols: null }), cols = columns(view(), null, { source: fresh });
  assert.equal(row(cols, "contracts").value, null);
  assert.match(row(cols, "contracts").reason, /No research replay of this candidate to take them from/);
  // #4911: the contracts the current month's universe holds are offered, as Paper offers them, and the rest named
  const less = row(columns(view(), null, { source: source(null, { lastSymbols: ["BTCUSDT", "ETHUSDT"], outside: ["ANTUSDT"], stopped: ["MOVRUSDT"] }) }), "contracts");
  assert.equal(less.value, "BTCUSDT, ETHUSDT");
  assert.match(less.reason, /1 of its last research replay's contracts are not in the current month's universe: ANTUSDT\. 1 of its last research replay's contracts are not trading on Binance now: MOVRUSDT\./);
  // #6509: a candidate replayed on the pool is offered this month's
  const pool = row(columns(view(), null, { source: source(null, { lastSymbols: ["BTCUSDT", "NEWUSDT"], pool: true, outside: [], stopped: ["MOVRUSDT"] }) }), "contracts");
  assert.equal(pool.value, "BTCUSDT, NEWUSDT");
  assert.match(pool.reason, /Its last research replay ran on the pool: this is the pool of this month\. 1 of the pool's contracts are not trading on Binance now: MOVRUSDT\./);
  assert.equal(pool.source, "The pool of this month");
  const early = row(columns(view(), null, { source: source(null, { lastSymbols: ["BTCUSDT"], pool: true, outside: null, stopped: [] }) }), "contracts");
  assert.equal(early.source, "Last research replay of this candidate");
  assert.match(early.reason, /does not hold this month's yet: these are that replay's own contracts\./);
  const gone = row(columns(view(), null, { source: source(null, { lastSymbols: [], outside: ["A1USDT", "A2USDT", "A3USDT", "A4USDT", "A5USDT"] }) }), "contracts");
  assert.equal(gone.value, null);
  assert.match(gone.reason, /A1USDT, A2USDT, A3USDT and 2 more\. Choose others/);
});

test("a refusal for memory says how much is needed and free, as the host said it", () => {
  assert.equal(model.refusalText("LIVE_MEMORY", "This run needs 4928 MiB"), "This run needs 4928 MiB");
  assert.match(model.refusalText("LIVE_MEMORY"), /too little free memory/);
});

test("leverage is a whole number from 1 to 125, its default from the Live settings", () => {
  const leverage = (value) => row(columns(view(), checked(), { edits: { leverage: value } }), "leverage");
  assert.deepEqual(["1", "20", "125", "0", "126", "2.5", "x"].map((value) => leverage(value).mark), ["pass", "pass", "pass", "fail", "fail", "fail", "fail"]);
  assert.equal(row(columns(view()), "leverage").source, "Default 3×");
});

test("with no saved key the API key row fails, saying where to save one, and the account check waits for it", () => {
  const v = view({ credentials: { live: [], demo: [] } }), cols = columns(v);
  assert.equal(row(cols, "key").mark, "fail");
  assert.match(row(cols, "key").reason, /Save a Binance Futures API key \(no withdrawals, restricted to this server's IP\) in Settings/);
  assert.match(model.checkBlocker({ view: v, source: source(found), edits: {}, environment: "live" }, true), /Needs a saved API key first \(Account: API key\)/);
  assert.equal(model.ready(cols), false);
});

test("a remote machine's missing key is saved with the machine's own command, never in Settings", () => {
  const said = "The machine's API keys are saved on the machine itself: sudo /opt/trade-exec/live-key save --environment live";
  for (const live of [[], [{ ...key, available: false }]]) {
    const v = view({ keysOnHost: true, credentials: { live, demo: [] } });
    assert.doesNotMatch(model.checkBlocker({ view: v, source: source(found), edits: {}, environment: "live" }, true), /Settings/);
    assert.equal(row(columns(v), "key").reason, live.length ? `Its copy on the server is gone. ${said}` : said);
  }
});

test("the account check waits for a key the server still holds and the leverage and brake Live prepares the run with", () => {
  const input = (over = {}, edits = {}) => ({ view: view(over), source: source(found), edits, checked: null, reading: null, environment: "live" });
  assert.equal(model.checkBlocker(input(), true), null);
  assert.match(model.checkBlocker(input({ credentials: { live: [{ ...key, available: false }], demo: [] } }), true),
    /Needs a saved API key first \(Account: API key\)/);
  assert.match(model.checkBlocker(input({}, { leverage: "0" }), true), /Needs a valid leverage first \(Strategy: Leverage\)/);
  for (const brake of ["0", "x", "101", "", "0.00001"])
    assert.match(model.checkBlocker(input({}, { drawdown_brake: brake }), true), /Needs a valid drawdown brake first \(Limits & start: Drawdown brake\)/, brake);
  for (const brake of [".5", "5.", "15.00001", " 10 "]) assert.equal(model.checkBlocker(input({}, { drawdown_brake: brake }), true), null, `Live takes ${brake} as sent`);
  for (const duration of ["-5", "1.5", "x"])
    assert.match(model.checkBlocker(input({}, { duration_seconds: duration }), true), /Needs a valid stop after first \(Limits & start: Stop after\)/, duration);
  for (const duration of ["", "0", "60"]) assert.equal(model.checkBlocker(input({}, { duration_seconds: duration }), true), null, duration);
});

test("the Demo switch binds the demo key alone, never the live one, and checks no key permissions it cannot read", () => {
  const live = view(), demo = { ...key, ref: "0123demo0123demo" };
  const cols = columns(live, checked(), { environment: "demo" });
  assert.equal(row(cols, "key").mark, "fail", "the live key is not the demo run's");
  assert.match(row(cols, "key").reason, /Binance Demo Trading API key/);
  assert.match(model.checkBlocker({ view: live, source: source(found), edits: {}, environment: "demo" }, true), /Needs a saved API key first/);
  const both = columns(view({ credentials: { live: [key], demo: [demo] } }), checked(), { environment: "demo" });
  assert.equal(row(both, "key").value, "Binance Demo · 0123demo");
  assert.equal(row(both, "withdraw").mark, "shown");
  assert.equal(row(both, "withdraw").required, false);
  assert.equal(model.ready(both), true);
});

test("missing replay evidence fails its row and holds back Start, not the account check, which shows the wallet (G-69)", () => {
  const missing = source({ state: "missing", replays: [], tolerance: "0.1" }), cols = columns(view(), checked(), { source: missing });
  assert.equal(row(cols, "evidence").mark, "fail");
  assert.match(row(cols, "evidence").reason, /Check account reads the wallet; Live then replays the candidate's newest sealed run on these contracts from it \(Account: Replay at wallet\)/);
  const input = { view: view(), source: missing, edits: {}, checked: null, reading: null, environment: "live" };
  assert.equal(model.checkBlocker(input, true), null, "the check reads the wallet a replay must start near");
  assert.equal(model.startBlocker(input), "Needs replay evidence first (Strategy: Replay evidence).");
  assert.equal(model.startBlocker({ ...input, source: source(found) }), null);
  assert.equal(model.ready(cols), false);
  // A failed check with no code is not blamed on the missing replay: the cause is unnamed, the missing replay a separate fact (#3919).
  const failed = columns(view(), checked({ hostState: "preflight_failed", accountCheck: { state: "failed", readAt: null, code: null } }), { source: missing });
  assert.equal(row(failed, "wallet").value, "100");
  assert.match(row(failed, "check").reason, /^Live refused the account for a reason it did not name;.* Separately, no replay backs the candidate yet/);
  assert.doesNotMatch(row(failed, "check").reason, /then stopped/);
  // A condition Live refuses before it looks at evidence is named, not blamed on the missing replay (#3908).
  const clock = columns(view(), checked({ accountCheck: { state: "failed", readAt: null, code: "LIVE_CLOCK" } }), { source: missing });
  assert.equal(row(clock, "check").reason, model.refusalText("LIVE_CLOCK"));
  const evidenceCode = columns(view(), checked({ accountCheck: { state: "failed", readAt: null, code: "LIVE_EVIDENCE_MISSING" } }), { source: missing });
  assert.match(row(evidenceCode, "check").reason, /no replay backs the candidate yet/);
  assert.match(row(columns(view(), checked({ accountCheck: { state: "failed", readAt: null, code: null } })), "check").reason, /^Live refused the account for a reason it did not name; [^.]*\.$/);
  // Once Live has kept the check's output, the row says which condition failed, not a list of guesses (#3891).
  assert.match(row(columns(view(), checked({ accountCheck: { state: "failed", readAt: null, code: "LIVE_MARGIN_MODE" } })), "check").reason, /cross margin/);
  for (const state of ["checking", "unknown"]) assert.equal(row(columns(view(), null, { source: source({ state, replays: [], tolerance: "0.1" }) }), "evidence").mark, "wait");
});

test("the closing history test is the first Strategy row: only a passed one opens the check, and it says why not", () => {
  const history = (over) => columns(view(), null, { source: source(found, { history: { ...passed, ...over } }) });
  const blocker = (over) => model.checkBlocker({ view: view(), source: source(found, { history: { ...passed, ...over } }), edits: {}, environment: "live" }, true);
  assert.equal(history({}).find((column) => column.title === "Strategy").rows[1].id, "history");
  assert.deepEqual([row(history({}), "history").mark, row(history({}), "history").required], ["pass", true]);
  assert.equal(blocker({}), null);
  const falsified = row(history({ state: "falsified" }), "history");
  assert.equal(falsified.mark, "fail");
  assert.match(falsified.reason, /^Line rsi judged it on the holdout and it fails the closing rule\. .*select another version/);
  assert.match(blocker({ state: "falsified" }), /\(Strategy: Closing history test\)/);
  const none = row(history({ state: "undecided", line: null, judgedOn: null, missing: ["line history"] }), "history");
  assert.deepEqual([none.mark, none.value], ["fail", "Undecided"]);
  assert.match(none.reason, /No closing history test of it yet\. Only its open line's test can decide it/);
  assert.match(row(history({ state: "undecided", missing: ["a holdout window", "a stop"] }), "history").reason, /^Not decided: a holdout window; a stop\./);
  for (const state of ["checking", "unknown"]) {
    assert.equal(row(history({ state }), "history").mark, "wait");
    assert.match(blocker({ state }), /Waiting for the closing history test/);
  }
  assert.equal(model.ready(history({ state: "undecided" })), false);
  assert.match(row(columns(view(), null, { source: source(found), reading: { max_drawdown: 0.1, annual_return: 0.5 } }), "Annual return").reason,
    /development period\. Shown only: the closing history test decides/);
});

test("replay evidence is read at the run's leverage, and waits for a valid one", () => {
  const cols = columns(view(), null, { edits: { leverage: "0" } });
  assert.deepEqual([row(cols, "evidence").mark, row(cols, "evidence").reason], ["fail", "Waits for a valid leverage."]);
  assert.notEqual(row(cols, "paper").reason, "Waits for a valid leverage.", "Paper reconciliation does not depend on the leverage");
  assert.match(row(columns(view(), null, { edits: { leverage: "5" } }), "evidence").reason, / at 5×, /);
  assert.equal(model.launchLeverage(view(), source(found), { leverage: "126" }), null);
  assert.equal(model.launchLeverage(view(), source(found), {}), "3");
});

test("the leverage is the last research replay's, 3x without one, and a typed one stays (#7061)", () => {
  const at = (over, edits = {}) => { const read = source(found, over), item = row(columns(view(), null, { source: read, edits }), "leverage");
    return [item.value, item.mark, item.source, model.launchValues(view(), read, edits).leverage]; };
  assert.deepEqual(at({ lastLeverage: "5" }), ["5", "pass", "Last research replay of this candidate", "5"]);
  assert.deepEqual(at({ lastLeverage: null }), ["3", "pass", "Default 3×", "3"]);
  assert.deepEqual(at({ lastLeverage: "5" }, { leverage: "3" }), ["3", "pass", "Last research replay 5×", "3"]);
  assert.deepEqual(at({ lastLeverage: "5" }, { leverage: "" }).slice(0, 2), ["", "fail"], "emptied to type another");
  const reading = { read: "reading", sourceHash: null, entryClass: null, lastSymbols: null, lastLeverage: null };
  assert.deepEqual(at(reading).slice(0, 3), [null, "wait", ""], "no default stands where the replay's is about to");
  assert.deepEqual(at(reading, { leverage: "3" }).slice(0, 2), ["3", "pass"]);
});

test("the Paper reconciliation says it is comparing, why none matches, or which run does; it holds back Start, not the account check (#3894)", async () => {
  const paper = (state, reasons = []) => columns(view(), null, { source: source(found, { paper: { state, paperId: state === "reconciled" ? 7 : null, reasons } }) });
  const blocker = (state, reasons = []) => model.checkBlocker({ view: view(), source: source(found, { paper: { state, paperId: null, reasons } }), edits: {}, environment: "live" }, true);
  assert.deepEqual([row(paper("reconciled"), "paper").value, row(paper("reconciled"), "paper").mark], ["Paper 7", "pass"]);
  for (const state of ["reconciled", "checking", "unreconciled", "failed", "unknown"]) assert.equal(blocker(state), null, state);
  const checking = row(paper("checking", ["the serving Live control has not finished comparing this candidate's Paper runs"]), "paper");
  assert.equal(checking.mark, "wait");
  assert.match(checking.reason, /^Checking: .* The serving Live control has not finished comparing/);
  const none = row(paper("unreconciled", ["Paper run 3: the run was held after an interruption"]), "paper");
  assert.deepEqual([none.value, none.mark], ["None", "fail"]);
  assert.match(none.reason, /^Paper run 3: the run was held after an interruption\. Run it in Paper on these contracts/);
  // The row's action (widgets/live/LiveLaunch.tsx LivePaperAction): start a Paper run here, or open the version's unsealed one and
  // say what remains, never a second run of the version.
  const paperModel = await namespace("model/liveLaunchRows.ts", { sources: ["model/liveLaunchText", "lib/liveRefusals", "lib/place"], packages: [] });
  const read = (state) => ({ state, paperId: null, reasons: [] });
  assert.deepEqual(["reconciled", "unknown", "checking", "unreconciled"].map((state) => paperModel.paperAction(read(state), null)), [null, null, "start", "start"]);
  assert.equal(paperModel.paperAction(read("unreconciled"), { paperId: 9, same: true }), "open");
  assert.equal(paperModel.paperAction(null, null), null, "nothing before Live answers");
  const active = (same) => row(columns(view(), null, { source: source(found, { paper: read("unreconciled"), paperActive: { paperId: 9, same } }) }), "paper").reason;
  assert.match(active(true), /Paper run 9 runs this version on these contracts\. Live needs a run that crossed two UTC midnights and ran ten minutes past the second: stop it on its run page only after that, to seal it; Live compares it once the market covers its minutes\.$/);
  assert.match(active(false), /Paper run 9 runs this version on other contracts; a version runs once at a time\./);
  // A comparison that failed says so, with its reason, instead of "Checking" for ever (#3912).
  const failed = row(paper("failed", ["Paper run 3: the comparison failed: the comparison container exited with status 137"]), "paper");
  assert.deepEqual([failed.value, failed.mark], ["Failed", "fail"]);
  assert.match(failed.reason, /^Paper run 3: the comparison failed: the comparison container exited with status 137\. Live compares again/);
  assert.equal(row(paper("unknown"), "paper").mark, "wait");
  for (const state of ["checking", "unreconciled", "failed", "unknown"]) assert.equal(model.ready(paper(state)), false, state);
});

test("the account rows answer from the check: modes, funds, and a replay that started near the wallet", () => {
  assert.equal(row(columns(view()), "hedge").mark, "wait", "nothing observed before the check");
  assert.match(row(columns(view(), checked({ venue: { ...checked().venue, hedgeMode: false } })), "hedge").reason, /needs hedge mode/);
  const floor = (wallet, available) => row(columns(view(), checked({ venue: { ...checked().venue, wallet, available } })), "budget");
  assert.deepEqual([floor("50", "50").value, floor("50", "50").mark], ["42.50", "pass"], "85% of the wallet, greyed, not a choice");
  assert.equal(floor("50", "40").mark, "fail", "more than is available");
  assert.deepEqual([floor("5000", "5000").value, floor("5000", "5000").mark], ["4250.00", "pass"], "no fixed cap: the floor follows the wallet");
  assert.equal(row(columns(view()), "budget").mark, "wait");
  const far = columns(view(), checked({ venue: { ...checked().venue, wallet: "200", available: "200" } }));
  assert.equal(row(far, "near").mark, "fail");
  assert.match(row(far, "near").reason, /within 10\.0% of the 200 USDT wallet\. Live can replay the candidate's newest sealed run from it\./);
  assert.equal(row(columns(view(), checked({ accountCheck: { state: "failed", readAt: null } })), "withdraw").mark, "fail");
});

test("a replay from the wallet: offered once the wallet is read and no replay is near it, then said as it goes (live/wallet_replay.py)", async () => {
  const wallet = await namespace("model/liveLaunchRows.ts", { sources: ["model/liveLaunchText", "lib/liveRefusals", "lib/place"], packages: [] });
  const item = (state, over = {}) => ({ trialId: 12, balance: "200.00", state, problems: [], reason: null, annualReturn: null, maxDrawdown: null, ...over });
  const far = { ...found, wallet: [] }, missing = { state: "missing", replays: [], tolerance: "0.1", wallet: [] };
  assert.equal(wallet.walletAction(far, null), false, "not before the account check reads the wallet");
  assert.equal(wallet.walletAction(far, "200"), true, "95 USDT is not near a 200 USDT wallet");
  assert.equal(wallet.walletAction(missing, "200"), true, "nor is no replay at all");
  assert.equal(wallet.walletAction(far, "100"), false, "near: nothing to replay");
  assert.equal(wallet.walletAction({ ...far, wallet: [item("replaying")] }, "200"), false, "one runs already");
  assert.equal(wallet.replayBalance("200.129999"), "200.12", "the wallet to the cent below");
  const row = (evidence, at = "200") => wallet.walletRow(evidence, at, null);
  assert.match(row(missing).reason, /^No replay of the candidate on these contracts\. Live can replay its newest sealed run on them from the 200 USDT wallet\.$/);
  assert.equal(row(missing).mark, "shown", "nothing is compared before any replay");
  const running = row({ ...missing, wallet: [item("replaying")] });
  assert.deepEqual([running.mark, running.required], ["wait", true]);
  assert.match(running.reason, /^Live is replaying sealed run 12 on these contracts from 200\.00 USDT on the execution image\./);
  const invalid = row({ ...far, wallet: [item("invalid", { problems: ["AUDIT_FAILED"] })] });
  assert.equal(invalid.mark, "fail");
  assert.match(invalid.reason, /did not pass its audit \(AUDIT_FAILED\); it backs no run\.$/);
  assert.match(row({ ...far, wallet: [item("failed", { reason: "the replay container exited 1: boom" })] }).reason, /Live could not replay sealed run 12 on these contracts from 200\.00 USDT: the replay container exited 1: boom\./);
  assert.match(row({ ...far, walletRefusal: "LIVE_REPLAY_BASE_MISSING" }).reason, /No passed sealed run of this candidate at this leverage/);
  const passed = row({ ...found, replays: [...found.replays, { trialId: 12, balance: "200.00" }], wallet: [item("passed", { annualReturn: 0.2, maxDrawdown: 0.1 })] });
  assert.deepEqual([passed.mark, passed.value], ["pass", "200.00"]);
  assert.match(passed.reason, /^Within 10\.0% of the wallet\. Replayed sealed run 12 on these contracts from 200\.00 USDT: its audit passed, 20\.0% a year, drawdown 10\.0%\. .*change or choose no strategy by it\.$/);
  // A run records the replays found when it was prepared: one found later changes the key, so the page prepares anew.
  assert.notEqual(wallet.evidenceKey(found), wallet.evidenceKey({ ...found, replays: [...found.replays, { trialId: 12, balance: "200.00" }] }));
  assert.equal(wallet.evidenceKey(missing), "");
});

test("readings are shown, never judged, and never hold back the start; another run on the account does", () => {
  const cols = columns(view(), checked(), { reading: { annual_return: 0.1, max_drawdown: 0.3 } });
  for (const id of ["Max drawdown", "Annual return"]) { assert.equal(row(cols, id).mark, "shown"); assert.equal(row(cols, id).required, false); }
  assert.equal(model.ready(cols), true);
  const other = { ...checked(), id: "web-other", running: true, hostState: "running" };
  const busy = columns(view({ runs: [other] }), checked());
  assert.match(row(busy, "alone").reason, /web-other still holds the account/);
  assert.equal(model.ready(busy), false);
  // An unresolved run whose custody sample is missing (account_owned null, live/views.py) still holds it.
  const unresolved = { ...checked(), id: "web-lost", running: false, hostState: "unresolved", accountOwned: null };
  const lost = columns(view({ runs: [unresolved] }), checked());
  assert.match(row(lost, "alone").reason, /web-lost (still holds|may still hold) the account/);
  assert.equal(model.ready(lost), false);
  const brake = (percent) => row(columns(view(), checked(), { edits: { drawdown_brake: percent } }), "drawdown_brake").mark;
  assert.deepEqual(["10", "15", "15.5", "0", "x"].map(brake), ["pass", "pass", "fail", "fail", "fail"], "at most the product's brake (15%)");
});

test("the real account is held over every machine: another's run, and one that does not answer until the user excuses it", async () => {
  const other = { id: "osaka/web-9", environment: "live", running: true, hostState: "running" };
  const alone = (extra) => row(columns(view(), checked(), extra), "alone");
  assert.match(alone({ elsewhere: [other] }).reason, /web-9 on osaka still holds the account/);
  assert.equal(alone({ elsewhere: [{ ...other, environment: null }] }).mark, "fail", "a run whose account is not known counts");
  assert.equal(alone({ elsewhere: [{ ...other, environment: "demo" }] }).mark, "pass");
  const untold = { ...other, running: false, hostState: null, accountOwned: null };
  assert.match(alone({ elsewhere: [untold] }).reason, /web-9 on osaka may still hold the account/, "the start would refuse it");
  for (const hostState of ["prepared", "preflight_complete", "preflight_failed"])
    assert.equal(alone({ elsewhere: [{ ...untold, hostState }] }).mark, "pass", `${hostState}: it never traded`);
  assert.equal(alone({ elsewhere: [other], environment: "demo" }).mark, "pass", "a demo run needs only its own machine's slot");
  const { slotHeld } = await namespace("model/liveLaunchRows.ts", { sources: ["model/liveLaunchText", "lib/liveRefusals", "lib/place"], packages: [] });
  assert.match(slotHeld([{ ...other, environment: "demo" }], null), /web-9 holds its one Live slot\. Paper can still run there/, "one Live run a machine, whatever its key");
  assert.equal(slotHeld([other], "osaka/web-9"), null, "the run this page prepared is no other");
  const silent = alone({ unread: ["osaka"] });
  assert.equal(silent.mark, "fail");
  assert.match(silent.reason, /osaka does not answer/);
  assert.equal(alone({ unread: ["osaka"], excused: ["osaka"] }).mark, "pass");
  assert.equal(alone({ unread: ["osaka"], excused: ["osaka"], elsewhere: [other] }).mark, "fail", "its last facts still count");
  assert.equal(alone({ awaited: ["osaka"] }).mark, "wait");
  const { unavailableReason } = await namespace("model/liveLaunchText.ts");
  const said = (reason) => unavailableReason(view({ reason, availability: "unavailable" }));
  assert.match(said("EXEC_REMOTE_HOST_KEY"), /host key is not the one registered/);
  assert.match(said("EXEC_LIVE_ABSENT"), /runs Paper only/);
});

test("a row says what is asked for it: being read, no answer, or neither where it waits for the user or another row (#7132)", () => {
  const asked = (cols) => Object.fromEntries(cols.flatMap((column) => column.rows).filter((r) => r.asked).map((r) => [r.id, r.asked]));
  assert.deepEqual(asked(columns(view())), {}, "all answered, the account check not asked: it waits for the user");
  // The candidate being read: its own rows turn, those read after it wait, and none fails meanwhile.
  const unread = (read) => columns(view(), null, { source: { ...source(null), read, sourceHash: null, entryClass: null, lastSymbols: null, outside: null, history: null, paper: null } });
  for (const [read, said] of [["reading", "reading"], ["unknown", "silent"]]) {
    const cols = unread(read);
    assert.deepEqual(asked(cols), { candidate: said, contracts: said, leverage: said });
    for (const id of ["candidate", "history", "contracts", "leverage", "evidence", "paper"]) assert.equal(row(cols, id).mark, "wait", `${read} ${id}`);
    for (const id of ["history", "evidence", "paper"]) assert.equal(row(cols, id).reason, "Read after the candidate.");
  }
  const at = (state, asking) => columns(view(), null, { source: source({ ...found, state, asking }, { history: { ...passed, state: state === "found" ? "passed" : state, asking }, paper: { state: state === "found" ? "reconciled" : state, paperId: 7, reasons: [], asking } }) });
  const three = (said, near = {}) => ({ history: said, evidence: said, paper: said, ...near }), walleted = { near: "reading" };
  assert.deepEqual(asked(at("checking")), three("reading"));
  assert.deepEqual(asked(at("unknown")), three("silent"));
  assert.deepEqual(asked(at("unknown", true)), three("reading", walleted), "asked again");
  assert.deepEqual([asked(at("found", true)), row(at("found", true), "history").mark], [three("reading", walleted), "pass"], "its last answer stays");
  // The account check: every row it answers, from the click on, with the last check's answers kept.
  const rows = ["check", "hedge", "multi", "trading", "wallet", "withdraw"].map((id) => [id, "reading"]);
  assert.deepEqual(asked(columns(view(), null, { checking: true })), Object.fromEntries(rows));
  const again = columns(view(), checked({ accountCheck: { state: "running", readAt: null, code: null } }));
  assert.deepEqual([asked(again), row(again, "hedge").mark], [Object.fromEntries(rows), "pass"]);
  // Live itself being read, or not answering; one that is not set up waits for someone to act.
  const held = (reason) => { const cols = columns(view({ availability: "unavailable", reason, credentials: { live: [], demo: [] }, planFields: [], notify: null })); return [row(cols, "key").asked, row(cols, "check").asked, row(cols, "drawdown_brake").asked]; };
  assert.deepEqual(held("LIVE_READING"), ["reading", undefined, "reading"]);
  for (const code of ["LIVE_UNAVAILABLE", "EXEC_REMOTE_UNAVAILABLE", null]) assert.deepEqual(held(code), ["silent", undefined, "silent"], String(code));
  assert.deepEqual(held("LIVE_NOT_CONFIGURED"), [undefined, undefined, undefined]);
  assert.equal(row(columns(view(), checked(), { awaited: ["osaka"] }), "alone").asked, "reading");
  // A version not found either is held back by Live, not refused; and a replay asked from the wallet turns its row.
  const both = columns(view({ availability: "unavailable", reason: "LIVE_READING" }), null, { source: { ...source(null), read: "reading", sourceHash: null } });
  assert.deepEqual([row(both, "candidate").mark, row(both, "candidate").asked], ["wait", "reading"]);
  assert.equal(row(columns(view(), checked(), { source: source({ ...found, asking: true }) }), "near").asked, "reading");
});

test("each of the three looks and reads differently, and an answer read again keeps its mark (#7132)", async () => {
  const { LiveLaunchColumn } = await namespace("widgets/live/LiveLaunchColumn.tsx", { stubs: { "icons/Icon": { Icon: ({ name }) => `[${name}]` },
    "ui/primitives": { Spinner: ({ size = 12 }) => `[turning ${size}]` }, "ui/Contracts": { Contracts: () => null }, "widgets/live/LiveDurationField": { LiveDurationField: () => null } } });
  const html = (over) => renderToStaticMarkup(createElement(LiveLaunchColumn, { index: 0, closed: false, column: { id: "s", title: "Strategy", rows: [{ id: "r", label: "Row", value: null, source: "", editable: false, required: true, mark: "wait", reason: null, ...over }] } }));
  assert.match(html({ asked: "reading" }), /title="being read">\[turning 16\].*Row: being read/);
  assert.match(html({ asked: "silent" }), /title="no answer">\[warning\].*Row: no answer/);
  assert.match(html({}), /title="waiting">\[untested\].*Row: waiting/);
  assert.match(html({ mark: "pass", value: "On", asked: "reading" }), /title="met">\[passed\].*title="being read" class="flex">\[turning 12\]/);
  assert.doesNotMatch(html({ mark: "pass", value: "On" }), /turning/);
});

test("the launch page has one scroll, and the check and start controls stand outside it (#7132)", async () => {
  const state = { draft: null, shown: [] }, render = await page(state), tree = render({ version: "rsi@4", view: view(), actions: {} });
  const scrolls = walk(tree).filter((node) => /overflow-y-auto/.test(node.props?.className ?? ""));
  assert.equal(scrolls.length, 1);
  assert.match(scrolls[0].props.className, /\brelative\b/, "it holds the rows' hidden labels, which else stretch the page under it");
  const names = (node) => walk(node).map((n) => n.type?.name).filter(Boolean), inside = names(scrolls[0]), foot = names(walk(tree).find((node) => node.type === "footer"));
  assert.deepEqual(inside.filter((name) => name === "LiveLaunchColumn").length, 3);
  assert.ok(inside.includes("LiveRunOn") && !inside.includes("LiveLaunchStart") && !inside.includes("FormButton"));
  assert.ok(foot.includes("LiveLaunchStart") && foot.includes("FormButton") && foot.includes("LiveEnvironmentSwitch"));
  // Why Live takes no run is said once: by the chosen machine's line, else above the form.
  const said = (machine, over = { availability: "unavailable", reason: "EXEC_REMOTE_UNAVAILABLE" }) => { state.machine = machine; return renderToStaticMarkup(createElement("div", null, walk(render({ version: "rsi@4", view: view(over), actions: {} })).filter((node) => node.props?.role === "status"))); };
  assert.equal(said("tokyo"), "<div></div>");
  assert.match(said(null), /not answering over SSH/);
  assert.match(said("tokyo", { reason: "LIVE_RELEASE_UNAVAILABLE" }), /switching to a new release/, "a machine that was read says its version there");
});

// The page with deterministic hooks: no effects, its own state slots, every element it returns inspected as props.
async function page(state) {
  const { react, render } = hooks();
  const exports = await namespace("widgets/live/LiveLaunch.tsx", { stubs: {
    "state/phone": { usePhone: () => false },
    react, "icons/Icon": { Icon: () => null }, "ui/IconButton": { IconButton: () => null },
    "widgets/live/LiveNoReply": { LiveNoReply: () => null },
    "state/paper": { usePaperRuns: () => null, useListingAt: () => null, activeRun: () => undefined, startPaper() {}, usePaperService: () => "absent", useStarting: () => false, useStartBlocked: () => null },
    "state/stage": { chooseRun() {} }, "state/shell": { showRunsPage() {} },
    "state/liveRun": { useLaunchReading: () => null,
      useLiveSource: (version) => version ? source(null, { candidate: version }) : null, useLiveEvidence: (read, symbols, leverage) => read && symbols && leverage ? found : null,
      useLiveHistory: (read) => read ? passed : null,
      useLivePaper: (read, symbols) => read && symbols ? reconciled : null },
    "state/liveTrading": { useLiveTrading: () => ({ places: state.places ?? [] }) }, "widgets/live/LiveRunOn": { LiveRunOn: () => null },
    "state/liveWorkspace": { useLivePlace: () => state.place, FRESH_DRAFT: { version: null, edits: {}, preparedId: null }, liveDraft: { get: () => state.draft, set: (next) => { state.draft = next; } },
      useLiveDraft: () => state.draft, openLiveCredentials: () => {}, showLiveRun: (id) => state.shown.push(id),
      useLiveEnvironment: () => state.environment ?? "live", liveEnvironment: { set: (next) => { state.environment = next; } } },
  } });
  return ({ version, view, actions }) => { state.place = { machine: state.machine ?? null, view, actions, read: true }; return render(exports.LiveLaunch, { version }); };
}
const named = (tree, name) => walk(tree).find((node) => node.type?.name === name);
const settle = () => new Promise((resolve) => setImmediate(resolve));

test("while the account check runs no column takes an edit, the limits included", async () => {
  const render = await page({ draft: { version: "rsi@4", edits: {}, preparedId: "web-check", backed: "12@95" }, shown: [] });
  let answer; const held = new Promise((resolve) => { answer = resolve; });
  const props = { version: "rsi@4", view: view({ runs: [checked()] }), actions: { prepare: async () => null, preflight: () => held, start: async () => null } };
  const open = (tree) => walk(tree).filter((node) => node.type?.name === "LiveLaunchColumn").map((node) => !!node.props.edit);
  const tree = render(props);
  assert.deepEqual(open(tree), [true, false, true]);
  walk(tree).find((node) => node.type?.name === "FormButton" && /Check/.test([node.props.children].flat().join(""))).props.onClick();
  assert.deepEqual(open(render(props)), [false, false, false]);
  answer(null);
  await settle();
});

test("the first click arms the start in place; the second starts the checked run with its source as the confirmation", async () => {
  const state = { draft: { version: "rsi@4", edits: {}, preparedId: "web-check", backed: "12@95" }, shown: [] }, calls = [];
  const render = await page(state);
  const actions = { prepare: async (input) => { calls.push(["prepare", input.candidate, input.symbols, input.values.duration_seconds]); return { outcome: "effect_recorded", target: { run_id: "web-new" } }; },
    preflight: async (id) => { calls.push(["preflight", id]); return { outcome: "effect_recorded", target: { run_id: id } }; },
    start: async (id, confirm) => { calls.push(["start", id, confirm]); return { outcome: "effect_recorded", target: { run_id: id } }; } };
  const props = { version: "rsi@4", view: view({ runs: [checked()] }), actions };
  let start = named(render(props), "LiveLaunchStart").props;
  assert.equal(start.ready, true);
  assert.equal(start.armed, false);
  start.arm();
  start = named(render(props), "LiveLaunchStart").props;
  assert.equal(start.armed, true);
  assert.deepEqual(calls, [], "arming sends nothing");
  start.start();
  await settle();
  assert.deepEqual(calls, [["start", "web-check", HASH]], "the run whose account was checked starts as it is");
  assert.deepEqual(state.shown, ["web-check"]);

  // A run checked before replay evidence existed records none (G-69): with evidence found now, a new one is prepared.
  state.draft = { ...state.draft, backed: "" }; calls.length = 0; state.shown.length = 0;
  named(render(props), "LiveLaunchStart").props.start();
  await settle();
  assert.deepEqual(calls, [["prepare", "rsi@4", ["BTCUSDT"], "8100"], ["start", "web-new", HASH]]);
  assert.equal(state.draft.backed, "12@95");
  state.draft = { ...state.draft, preparedId: "web-check" }; state.shown.length = 0;

  // Other contracts prepare a run on them first; a refused start is said plainly and shows no run.
  state.draft = { ...state.draft, edits: { contracts: "ethusdt" } }; calls.length = 0; state.shown.length = 0;
  actions.start = async (id, confirm) => { calls.push(["start", id, confirm]); return { outcome: "refused", code: "LIVE_ACCOUNT_OWNED", target: { run_id: id } }; };
  named(render(props), "LiveLaunchStart").props.start();
  await settle();
  assert.deepEqual(calls, [["prepare", "rsi@4", ["ETHUSDT"], "8100"], ["start", "web-new", HASH]]);
  assert.deepEqual(state.shown, []);
  const after = named(render(props), "LiveLaunchStart").props;
  assert.match(after.refused, /Another Live run still holds the account/, "a refused start is said at Start, not in a banner");
  assert.equal(after.armed, false);
});

test("check account prepares the selected version on its contracts and asks for its account check, never a start", async () => {
  const state = { draft: null, shown: [] }, calls = [];
  const render = await page(state);
  const actions = { prepare: async (input) => { calls.push(`prepare ${input.candidate} ${input.symbols.join(",")} ${input.environment}`); return { outcome: "effect_recorded", target: { run_id: "web-check" } }; },
    preflight: async (id) => { calls.push(`preflight ${id}`); return { outcome: "effect_recorded", target: { run_id: id } }; }, start: async () => { calls.push("start"); } };
  const props = { version: "rsi@4", view: view(), actions };
  const button = (tree) => walk(tree).find((node) => node.type?.name === "FormButton" && /Check/.test(String(node.props.children)));
  button(render(props)).props.onClick();
  await settle();
  assert.deepEqual(calls, ["prepare rsi@4 BTCUSDT live", "preflight web-check"]);
  assert.equal(state.draft.preparedId, "web-check");
  assert.equal(state.draft.version, "rsi@4");
  const waiting = named(render(props), "LiveLaunchStart").props;
  assert.equal(waiting.ready, false, "start waits for the check's answer");
  assert.deepEqual(waiting.waiting, ["Account"], "the line names the column still waiting, not each row");

  // Typing the default contracts back is no edit.
  named(render(props), "LiveLaunchColumn").props.edit("contracts", "BTCUSDT");
  assert.deepEqual(state.draft.edits, {});

  // The Demo switch: a demo run is prepared anew with the demo key, never the live run checked above.
  state.environment = "demo";
  const demoProps = { ...props, view: view({ credentials: { live: [key], demo: [{ ...key, ref: "0123demo0123demo" }] },
    runs: [checked({ id: "web-check", hostState: "preflight_complete" })] }) };
  calls.length = 0;
  button(render(demoProps)).props.onClick();
  await settle();
  assert.deepEqual(calls, ["prepare rsi@4 BTCUSDT demo", "preflight web-check"]);
  assert.equal(named(render(demoProps), "LiveLaunchStart").props.demo, true);
});

test("typed contracts take a non-ASCII coin as the market names it (market/sources.py SYMBOL)", async () => {
  const { contractsOf } = await namespace("model/liveLaunchText.ts", { sources: ["lib/place", "lib/liveRefusals"], packages: [] });
  assert.deepEqual(contractsOf("币安人生usdt, BTCUSDT"), ["币安人生USDT", "BTCUSDT"]);
  assert.equal(contractsOf("BTC_USDT"), null);
});
