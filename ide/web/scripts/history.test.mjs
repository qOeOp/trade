// The History page's heatmap model (model/history.ts): shared columns across lines, cells by column, the thick-border
// rule, the colour steps, the hidden rows and the orders.
import assert from "node:assert/strict";
import { test } from "node:test";
import { namespace } from "./load.mjs";

const h = await namespace("model/history.ts", { sources: ["model/heat", "model/historyReading", "lib/format", "lib/time"], packages: [] });
const hr = await namespace("model/historyReading.ts", { sources: ["lib/format", "lib/time"], packages: [] });
const cell = (kind, label, annual = 0.1, dd = 0.1, extra = {}) => ({ trial_id: 1, kind, label, trade_start: "", trade_end: "", status: "passed",
  whole_year: kind === "veto", short: false, measures: { annual_return: annual, mark_max_drawdown: dd, sharpe_365: 1, cycles: 3, plan_win_rate: 0.5 }, ...extra });
// A summary as report/history.py's _summary gives it: a decided verdict on the veto years and the holdout.
const decided = (veto = {}, holdout = {}, extra = {}) => ({
  veto: { whole_years: 3, profitable_years: 2, median_annual_return: 0.1, worst_annual_return: -0.1, worst_mark_max_drawdown: 0.15,
          years_meeting_targets: 1, meets_targets: false, ...veto },
  holdout: { annual_return: 0.1, mark_max_drawdown: 0.1, meets_targets: false, deflated_sharpe: 0.4, ...holdout },
  meets_targets: false, judged_on: "veto and holdout", missing: [], ...extra });
const row = (run, cells, veto = {}, holdout = {}, extra = {}) => ({ source_sha256: `s${run}`, candidate: `c@${run}`, run,
  development: cell("development", "development"), cells, control_reproduces: true, summary: decided(veto, holdout, extra) });
const line = (rows) => ({ line: "l", closed: true, dev_start: "", dev_end: "", targets: { max_drawdown: 0.2, annual_return: 0.3 }, participants: rows.length, research_trials: 9, rows });

test("every line shares the calendar-year columns, then development, holdout and forward", () => {
  const a = line([row(1, [cell("veto", "2021"), cell("holdout", "holdout")])]), b = line([row(2, [cell("veto", "2019"), cell("veto", "2020")])]);
  assert.deepEqual(h.columns([a, b]).map((c) => c.id), ["2019", "2020", "2021", "development", "holdout", "forward"]);
  const [r] = a.rows, cols = h.columns([a, b]);
  assert.equal(h.cellAt(r, cols[2]).label, "2021");
  assert.equal(h.cellAt(r, cols[0]), null, "a year the row has no run of");
  assert.equal(h.cellAt(r, cols[3]).kind, "development");
  assert.equal(h.cellAt(r, cols[4]).kind, "holdout");
});

test("a cell without measures reads Invalid or No run, never Running: an interrupted run's status stays null (#4179)", () => {
  assert.equal(h.unreadLabel(cell("veto", "2020", 0, 0, { status: "invalid", measures: undefined })), "Invalid");
  assert.equal(h.unreadLabel(cell("veto", "2020", 0, 0, { status: "invalid", untradable: true, measures: undefined })), "No warm-up", "no contract held the declared warm-up (#5437)");
  assert.equal(h.unreadLabel(cell("holdout", "holdout", 0, 0, { status: null, measures: undefined })), "No run");
});

test("the star is report/history.py's own judgment of a segment a verdict reads, never one the page makes", () => {
  assert.equal(h.meetsBoth(cell("veto", "2020", 0.35, 0.15, { meets_targets: true })), true);
  assert.equal(h.meetsBoth(cell("veto", "2020", 0.35, 0.25, { meets_targets: false })), false);
  assert.equal(h.meetsBoth(cell("development", "development", 0.35, 0.15)), false, "no verdict reads the development run, whatever it reads");
  assert.equal(h.meetsBoth(cell("veto", "2021-01", 0.35, 0.15, { whole_year: false, meets_targets: null })), false, "a part year is read in no verdict");
  assert.equal(h.meetsBoth(null), false);
});

test("a cut holdout counts in no verdict: no star, and the holdout Sharpe order passes over it (#4171)", () => {
  const cut = cell("holdout", "holdout", 0.35, 0.15, { cut: true });
  assert.equal(h.meetsBoth(cut), false, "the market ended before the planned holdout: read in no verdict");
  assert.deepEqual([cut, { ...cut, short: true }, { ...cut, cut: false }, cell("veto", "2020")].map(h.counted), [false, false, true, true]);
  const held = (run, sharpe, extra) => row(run, [cell("holdout", "holdout", 0.1, 0.1, { ...extra, measures: { annual_return: 0.1, mark_max_drawdown: 0.1,
    sharpe_365: sharpe, cycles: 3, plan_win_rate: 0.5 } })]);
  const a = held(1, 3, { cut: true }), b = held(2, 1, {}), c = held(3, 2, { short: true });
  assert.deepEqual(h.ordered([a, b, c], "holdout_sharpe").map((r) => r.run), [2, 1, 3], "a cut or short holdout's Sharpe sorts as unknown");
});

test("returns colour by sign and size; rows with no edge hide; orders put unknowns last", () => {
  assert.deepEqual([-0.5, -0.2, -0.05, 0.01, 0.05, 0.2, 0.5, null].map(h.returnStep), [-3, -2, -1, 0, 1, 2, 3, null]);
  assert.deepEqual(h.RETURN_RANGES, ["below −40%", "−40% to −15%", "−15% to −2%", "−2% to +2%", "+2% to +15%", "+15% to +40%", "above +40%"]);
  const a = row(1, [], { median_annual_return: 0, years_meeting_targets: 0 }), b = row(2, [], { median_annual_return: 0.4, years_meeting_targets: 3 }),
        c = { ...row(3, []), summary: null };
  assert.deepEqual([a, b, c].map(h.noEdge), [false, false, false], "a holdout that made money keeps a row; a row whose control differs has no summary");
  assert.deepEqual(h.ordered([a, b, c], "median").map((r) => r.run), [2, 1, 3]);
  assert.deepEqual(h.ordered([a, b, c], "meeting").map((r) => r.run), [2, 1, 3]);
  assert.deepEqual(h.ordered([a, b, c], "development").map((r) => r.run), [1, 2, 3]);
});

test("the holdout orders: its return and Sharpe highest first, its drawdown lowest first, unknowns last", () => {
  const held = (run, annual, dd, sharpe) => ({ ...row(run, [cell("holdout", "holdout", annual, dd, { measures: { annual_return: annual, mark_max_drawdown: dd,
    sharpe_365: sharpe, cycles: 3, plan_win_rate: 0.5 } })], {}, { annual_return: annual, mark_max_drawdown: dd }) });
  const a = held(1, 0.1, 0.3, 0.2), b = held(2, 0.3, 0.1, 1.5), c = held(3, -0.2, 0.2, -0.4), d = { ...row(4, []), summary: null };
  assert.deepEqual(h.ordered([a, b, c, d], "holdout_return").map((r) => r.run), [2, 1, 3, 4]);
  assert.deepEqual(h.ordered([a, b, c, d], "holdout_sharpe").map((r) => r.run), [2, 1, 3, 4]);
  assert.deepEqual(h.ordered([a, b, c, d], "holdout_drawdown").map((r) => r.run), [2, 3, 1, 4]);
});

test("the cause class: a development gain lost outside it, gains on both outside parts, or the rest", () => {
  const of = (dev, median, holdout, veto = {}) => h.cause({ ...row(1, [], { median_annual_return: median, ...veto }, { annual_return: holdout }),
    development: cell("development", "development", dev) });
  assert.equal(of(0.2, -0.1, 0.1), "sign_flip", "the veto years' median lost");
  assert.equal(of(0.2, 0.1, -0.1), "sign_flip", "the holdout lost");
  assert.equal(of(0.2, 0.1, 0.05), "positive_outside");
  assert.equal(of(-0.1, 0.1, 0.05), "positive_outside", "whatever the development period did");
  assert.equal(of(-0.1, -0.1, -0.1), "other", "no gain to flip");
  assert.equal(of(0.2, null, 0.1, { whole_years: 0 }), "positive_outside", "with no whole veto year the holdout alone counts");
  assert.equal(of(0.2, 0.1, 0), "other", "a flat holdout");
  assert.equal(h.cause({ ...row(1, []), summary: null }), "other", "no summary");
});

test("a row hides only when the verdict rejects it and neither the veto years nor the holdout made money (20261120-02)", () => {
  const hidden = (...args) => h.noEdge(row(1, [], ...args));
  assert.equal(hidden({ median_annual_return: 0 }, { annual_return: -0.05 }), true);
  assert.equal(hidden({ median_annual_return: -0.1 }, { annual_return: 0.2 }), false, "a positive holdout is not hidden");
  assert.equal(hidden({ median_annual_return: 0.05 }, { annual_return: -0.2 }), false, "positive veto years are not hidden");
  assert.equal(hidden({ whole_years: 0, profitable_years: 0, median_annual_return: null, worst_annual_return: null, worst_mark_max_drawdown: null,
                        years_meeting_targets: null, meets_targets: null }, { annual_return: -0.1 }, { judged_on: "holdout" }), true,
    "with no whole veto year the holdout alone decides");
  assert.equal(hidden({ median_annual_return: -0.1, meets_targets: null }, { annual_return: -0.1 }, { meets_targets: null, judged_on: null, missing: ["veto 2022"] }),
    false, "an undecided row is not rejected, so not hidden");
  assert.equal(hidden({ median_annual_return: -0.1 }, { annual_return: -0.1 }, { meets_targets: true }), false, "a verdict that meets the targets is never hidden");
});

test("the holdout's earlier searches: a count when the API gave one, zero is a count, no field is unknown", () => {
  const shared = { ...line([]), holdout_prior_trials: { trials: 3, instruments: ["BTCUSDT"], by_line: [
    { line: "rsi-twin", purpose: "history", trials: 2 }, { line: null, purpose: "explore", trials: 1 }] } };
  assert.equal(h.priorTrials(shared), 3);
  assert.deepEqual(h.priorGroups(shared), ["rsi-twin, history: 2 trials", "no line, explore: 1 trial"]);
  const none = { ...line([]), holdout_prior_trials: { trials: 0, instruments: ["BTCUSDT"], by_line: [] } };
  assert.equal(h.priorTrials(none), 0, "none counted here, not unknown");
  assert.deepEqual(h.priorGroups(none), []);
  assert.equal(h.priorTrials({ ...line([]), holdout_prior_trials: null }), null, "before the line's first research trial");
  assert.equal(h.priorTrials(line([])), null, "a server that does not send it");
  assert.deepEqual(h.priorGroups(line([])), []);
});

const summary = (extra = {}) => ({ veto: { whole_years: 2 }, holdout: {}, meets_targets: null, judged_on: null, ...extra });

test("an undecided verdict says what it lacks, in the API's order; the veto tip names the years without a reading (20261114-12)", () => {
  assert.deepEqual(h.missingWords(["veto 2022", "veto 2023", "control", "holdout", "targets"]),
    ["the 2022 veto year", "the 2023 veto year", "the control run", "a countable holdout", "the line's targets"]);
  assert.deepEqual(h.missingWords(["something new"]), ["something new"], "a name the page does not know shows as it came");
  assert.deepEqual(h.missingWords(undefined), [], "a server before the field");
  assert.deepEqual(h.missingYears(["veto 2022", "control"]), ["the 2022 veto year"]);
  assert.equal(h.listed(["a"]), "a");
  assert.equal(h.listed(["a", "b", "c"]), "a, b and c");
  const year = summary({ missing: ["veto 2022", "control"] });
  assert.equal(h.combinedTip(year), "Undecided: no reading of the 2022 veto year and the control run. A verdict needs every reading it is defined on, unless a part already falls short");
  assert.equal(h.vetoTip(year), "No verdict: no readings for the 2022 veto year, so the veto years are not judged");
  const control = summary({ missing: ["control"] });
  assert.match(h.combinedTip(control), /no reading of the control run/);
  assert.match(h.vetoTip(control), /^Every whole veto year's drawdown within the limit/, "its years are read: the veto rule stands");
});

test("the veto tip names the years read in no verdict; a cell names its segment's other trials (#4179)", () => {
  assert.equal(h.vetoTip(summary({ veto: { whole_years: 2, uncovered: ["2019-10", "2020-10"] } })),
    "Every whole veto year's drawdown within the limit and their median return at least the minimum. Not read: 2019-10 and 2020-10, which this participant's data does not cover whole or long enough for its warm-up");
  assert.match(h.vetoTip(summary({ veto: { whole_years: 2, uncovered: [] } })), /minimum$/, "nothing uncovered: the rule alone");
  assert.equal(h.supersededWords(cell("veto", "2020", 0.1, 0.1, { superseded: [7, 9] })), "Other trials of this segment: 7 and 9, kept in the ledger");
  assert.equal(h.supersededWords(cell("holdout", "holdout", 0.1, 0.1, { superseded: [4] })), "Other trial of this segment: 4, kept in the ledger", "an earlier or a later one: the words say neither");
  assert.equal(h.supersededWords(cell("veto", "2020", 0.1, 0.1, { superseded: [] })), null);
  assert.equal(h.supersededWords(cell("development", "development")), null, "the research run carries none");
});

test("a decided verdict keeps its tips; without the field the old words stand", () => {
  assert.equal(h.combinedTip(summary({ meets_targets: true, judged_on: "holdout", missing: [] })), "On the holdout alone: no whole veto year counts");
  assert.equal(h.combinedTip(summary({ meets_targets: true, judged_on: "veto and holdout", missing: [] })), "On the veto years and the holdout");
  assert.equal(h.combinedTip(summary()), "Nothing countable to judge");
  // #3895: a part short of the targets decides, whatever is missing.
  assert.equal(h.combinedTip(summary({ meets_targets: false, judged_on: "holdout", missing: ["veto 2021-01"] })),
    "Short of the targets on the holdout, which no reading of the 2021-01 veto year can change");
  assert.equal(h.combinedTip(summary({ meets_targets: false, judged_on: "veto", missing: ["holdout"] })),
    "Short of the targets on the veto years, which no reading of a countable holdout can change");
  assert.equal(h.vetoTip(summary({ veto: { whole_years: 0 } })), "No whole veto year to judge");
  assert.equal(h.vetoTip(summary({ veto: { whole_years: 1, meets_targets: false }, missing: ["veto 2019-10"] })),
    "Short of the targets on the whole veto years read, which no reading of the 2019-10 veto year can change", "#4072");
});

test("the picked replay's way on: its version when Details shows one of its trials on the page, else nothing", () => {
  const meets = row(1, [cell("holdout", "holdout", 0.4, 0.1, { trial_id: 11 })], {}, {}, { meets_targets: true });
  const lines = [{ ...line([meets]), line: "momentum" }];
  assert.equal(h.pickedWay(lines, { version: null, trial: null }), null);
  assert.equal(h.pickedWay(lines, { version: "c@1", trial: null }), null, "Details shows no trial of it");
  assert.equal(h.pickedWay(lines, { version: "other@1", trial: 1 }), null, "not a participant on the page");
  assert.equal(h.pickedWay(lines, { version: "c@1", trial: 11 }), "c@1");
});

test("a cell's colour follows the measure shown; the headers that order the rows", () => {
  const m = cell("veto", "2020", 0.5, 0.35).measures;
  assert.equal(h.metricStep("annual_return", m), 3, "a 50% year is the brightest up");
  assert.equal(h.metricStep("mark_max_drawdown", m), -3, "the same year's 35% drawdown is the deepest down, not its return's colour");
  assert.deepEqual([0.02, 0.1, 0.2, 0.3].map((dd) => h.metricStep("mark_max_drawdown", { ...m, mark_max_drawdown: dd })), [0, -1, -2, -3]);
  assert.deepEqual([-2.5, 0.1, 1.2, null].map((s) => h.metricStep("sharpe_365", { ...m, sharpe_365: s })), [-3, 0, 2, null]);
  assert.match(h.colourWords("mark_max_drawdown"), /^max drawdown/);
  assert.equal(h.headerOrder("holdout", "mark_max_drawdown"), "holdout_drawdown");
  assert.equal(h.headerOrder("holdout", "annual_return"), "holdout_return");
  assert.deepEqual(["development", "Median", "Meeting", "2021", "Verdict"].map((c) => h.headerOrder(c, "sharpe_365")),
    ["development", "median", "meeting", null, null]);
});

test("an invalid cell names its cause; a decided miss says where it falls short; rows sort closest to the targets first", () => {
  assert.deepEqual([undefined, [], ["UNPROTECTED_POSITION"], ["FILL_ABOVE_BAR_VOLUME", "UNPROTECTED_POSITION"], ["NEW_CODE"], ["INTEGRITY_REPORTED_FAILED", "RUNNER_INTEGRITY_FAILED"]].map(hr.causeWord),
                   ["Invalid", "Invalid", "No stop", "Fill > volume +1", "NEW_CODE", "Integrity"]);
  const targets = { max_drawdown: 0.15, annual_return: 0.2 };
  const ddOnly = row(1, [], { meets_targets: true }, { annual_return: 0.21, mark_max_drawdown: 0.19, meets_targets: false });
  const both = row(2, [], { meets_targets: false, median_annual_return: 0.05, worst_mark_max_drawdown: 0.1 }, { annual_return: 0.14, mark_max_drawdown: 0.19, meets_targets: false });
  assert.deepEqual(hr.shortfalls(ddOnly, targets), ["Holdout DD 19.00% > 15.00%"]);
  assert.deepEqual(hr.shortfalls(both, targets), ["Veto return 5.00% < 20.00%", "Holdout return 14.00% < 20.00%", "Holdout DD 19.00% > 15.00%"]);
  assert.deepEqual([hr.shortOf(both, targets, "Veto"), hr.shortOf(both, targets, "Holdout")], [{ ret: true, dd: false }, { ret: true, dd: true }]);
  assert.deepEqual(hr.shortfalls({ ...ddOnly, summary: { ...ddOnly.summary, meets_targets: null } }, targets), ["Holdout DD 19.00% > 15.00%"], "a part judged short shows while the verdict waits");
  assert.deepEqual(hr.shortfalls(row(5, [], { meets_targets: true }, { meets_targets: null, annual_return: 0.1, mark_max_drawdown: 0.3 }), targets), [], "an unjudged part names nothing");
  const far = row(3, [], {}, { annual_return: -0.1, mark_max_drawdown: 0.4 }), none = { ...row(4, []), summary: null };
  assert.deepEqual(h.ordered([far, none, both, ddOnly], "closest", targets).map((r) => r.run), [1, 2, 3, 4], "nearest first, no reading last");
  const badVeto = row(6, [], { median_annual_return: -0.3, worst_mark_max_drawdown: 0.4 }, { annual_return: 0.3, mark_max_drawdown: 0.1 });
  const meetsBoth = row(7, [], { median_annual_return: 0.25, worst_mark_max_drawdown: 0.1 }, { annual_return: 0.25, mark_max_drawdown: 0.1 });
  assert.deepEqual(h.ordered([badVeto, meetsBoth], "closest", targets).map((r) => r.run), [7, 6], "a holdout that meets does not hide the veto years");
  const waiting = row(8, [], { median_annual_return: 0.25, worst_mark_max_drawdown: 0.1 }, {}), meets = row(9, [], {}, {}, { meets_targets: true });
  assert.deepEqual(h.ordered([waiting, meets], "closest", targets).map((r) => r.run), [9, 8], "a meeting row comes before an undecided one with nothing short");
});

test("the holdout's years get their own columns, the verdicts are counted, and the year tiles read the command's years", () => {
  const years = [{ label: "2024-10", days: 365, annual_return: 0.5, close_drawdown: 0.09 }, { label: "2025-10", days: 365, annual_return: -0.05, close_drawdown: 0.16 }];
  const a = line([row(1, [cell("holdout", "holdout", 0.2, 0.19, { years })], {}, {}, { meets_targets: true }), row(2, [cell("holdout", "holdout")]), { ...row(3, []), summary: null }]);
  assert.deepEqual(h.columns([a]).map((c) => c.id), ["development", "holdout", "holdout-1", "holdout-2", "forward"]);
  assert.deepEqual(h.columns([line([row(2, [cell("holdout", "holdout")])])]).map((c) => c.id), ["development", "holdout", "forward"], "no years, no year columns");
  assert.equal(hr.holdoutYear(a.rows[0], 1).annual_return, -0.05);
  assert.equal(hr.holdoutYear(a.rows[1], 0), null);
  assert.deepEqual(hr.verdictCounts(a), { meets: 1, misses: 1, undecided: 1 });
});
