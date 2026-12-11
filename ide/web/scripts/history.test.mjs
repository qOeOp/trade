// The History page's heatmap model (model/history.ts): shared columns across lines, cells by column, the drawdown
// surprise marks, the colour steps, the hidden rows and the orders.
import assert from "node:assert/strict";
import { test } from "node:test";
import { namespace } from "./load.mjs";

const h = await namespace("model/history.ts", { sources: ["model/heat"], packages: [] });
const cell = (kind, label, annual = 0.1, dd = 0.1, extra = {}) => ({ trial_id: 1, kind, label, trade_start: "", trade_end: "", status: "passed",
  whole_year: kind === "veto", short: false, measures: { annual_return: annual, mark_max_drawdown: dd, sharpe_365: 1, cycles: 3, plan_win_rate: 0.5 }, ...extra });
// The falsification readings as report/history.py's _falsification gives them: the 2020 veto year and the holdout read.
const falsification = (extra = {}) => ({ sharpe_upper: -0.2, days: 730, power: { days: 730, sharpe_1: 0.0011, sharpe_0: 0.05, method: "normal approximation" },
  drawdowns: [{ segment: "veto 2020", days: 365, drawdown: 0.5, limit: 0.3, surprise: true }, { segment: "holdout", days: 365, drawdown: 0.1, limit: 0.3, surprise: false }],
  falsified_by: ["sharpe", "drawdown veto 2020"], false_falsification_at_most: 0.07, ...extra });
// A summary as report/history.py's _summary gives it: a decided verdict on the veto years and the holdout.
const decided = (veto = {}, holdout = {}, extra = {}) => ({
  veto: { whole_years: 3, profitable_years: 2, median_annual_return: 0.1, worst_annual_return: -0.1, worst_mark_max_drawdown: 0.15, ...veto },
  holdout: { annual_return: 0.1, mark_max_drawdown: 0.1, deflated_sharpe: 0.4, ...holdout },
  falsification: falsification(), state: "falsified", judged_on: "veto and holdout", missing: [], worst_mark_max_drawdown: 0.2, ...extra });
const row = (run, cells, veto = {}, holdout = {}, extra = {}) => ({ source_sha256: `s${run}`, candidate: `c@${run}`, run,
  development: cell("development", "development"), cells, control_reproduces: true, summary: decided(veto, holdout, extra) });
const line = (rows) => ({ line: "l", closed: true, dev_start: "", dev_end: "", participants: rows.length, research_trials: 9, rows });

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
  assert.equal(h.unreadLabel(cell("holdout", "holdout", 0, 0, { status: null, measures: undefined })), "No run");
});

test("a cell carries the drawdown rule's reading of its segment, if the verdict read it", () => {
  const r = row(1, []);
  assert.equal(h.drawdownOf(r, cell("veto", "2020")).surprise, true);
  assert.equal(h.drawdownOf(r, cell("holdout", "holdout")).surprise, false);
  assert.equal(h.drawdownOf(r, cell("veto", "2021")), null, "a year the rule did not read");
  assert.equal(h.drawdownOf(r, cell("veto", "2020", 0.1, 0.1, { whole_year: false })), null, "a part year joins no rule");
  assert.equal(h.drawdownOf(r, cell("veto", "2020", 0.1, 0.1, { short: true })), null, "a short segment counts in nothing");
  assert.equal(h.drawdownOf(r, cell("veto", "2020", 0.1, 0.1, { measures: undefined })), null, "an invalid run has no measures");
  assert.equal(h.drawdownOf({ ...r, summary: null }, cell("veto", "2020")), null, "no summary");
});

test("a cut holdout counts in no verdict: no mark, and the holdout Sharpe order passes over it (#4171)", () => {
  const cut = cell("holdout", "holdout", 0.35, 0.15, { cut: true });
  assert.equal(h.drawdownOf(row(1, []), cut), null, "the market ended before the planned holdout: read in no verdict");
  assert.notEqual(h.drawdownOf(row(1, []), { ...cut, cut: false }), null);
  assert.deepEqual([cut, { ...cut, short: true }, { ...cut, cut: false }, cell("veto", "2020")].map(h.counted), [false, false, true, true]);
  const held = (run, sharpe, extra) => row(run, [cell("holdout", "holdout", 0.1, 0.1, { ...extra, measures: { annual_return: 0.1, mark_max_drawdown: 0.1,
    sharpe_365: sharpe, cycles: 3, plan_win_rate: 0.5 } })]);
  const a = held(1, 3, { cut: true }), b = held(2, 1, {}), c = held(3, 2, { short: true });
  assert.deepEqual(h.ordered([a, b, c], "holdout_sharpe").map((r) => r.run), [2, 1, 3], "a cut or short holdout's Sharpe sorts as unknown");
});

test("returns colour by sign and size; rows with no edge hide; orders put unknowns last", () => {
  assert.deepEqual([-0.5, -0.2, -0.05, 0.01, 0.05, 0.2, 0.5, null].map(h.returnStep), [-3, -2, -1, 0, 1, 2, 3, null]);
  assert.deepEqual(h.RETURN_RANGES, ["below −40%", "−40% to −15%", "−15% to −2%", "−2% to +2%", "+2% to +15%", "+15% to +40%", "above +40%"]);
  const a = row(1, [], { median_annual_return: 0 }, {}, { falsification: falsification({ sharpe_upper: -0.5 }) }),
        b = row(2, [], { median_annual_return: 0.4 }, {}, { falsification: falsification({ sharpe_upper: 1.2 }) }), c = { ...row(3, []), summary: null };
  assert.deepEqual([a, b, c].map(h.noEdge), [false, false, false], "a holdout that made money keeps a row; a row whose control differs has no summary");
  assert.deepEqual(h.ordered([a, b, c], "median").map((r) => r.run), [2, 1, 3]);
  assert.deepEqual(h.ordered([a, b, c], "sharpe_upper").map((r) => r.run), [2, 1, 3]);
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

test("a row hides only when the verdict falsifies it and neither the veto years nor the holdout made money (20261120-02)", () => {
  const hidden = (...args) => h.noEdge(row(1, [], ...args));
  assert.equal(hidden({ median_annual_return: 0 }, { annual_return: -0.05 }), true);
  assert.equal(hidden({ median_annual_return: -0.1 }, { annual_return: 0.2 }), false, "a positive holdout is not hidden");
  assert.equal(hidden({ median_annual_return: 0.05 }, { annual_return: -0.2 }), false, "positive veto years are not hidden");
  assert.equal(hidden({ whole_years: 0, profitable_years: 0, median_annual_return: null, worst_annual_return: null, worst_mark_max_drawdown: null },
                      { annual_return: -0.1 }, { judged_on: "holdout" }), true, "with no whole veto year the holdout alone decides");
  assert.equal(hidden({ median_annual_return: -0.1 }, { annual_return: -0.1 }, { state: "undecided", judged_on: null, missing: ["veto 2022"] }),
    false, "an undecided row is not falsified, so not hidden");
  assert.equal(hidden({ median_annual_return: -0.1 }, { annual_return: -0.1 }, { state: "unfalsified" }), false, "an unfalsified row is never hidden");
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

const summary = (extra = {}) => ({ veto: { whole_years: 2 }, holdout: {}, state: "undecided", judged_on: null, missing: [],
  falsification: falsification({ sharpe_upper: null, days: null, power: null, drawdowns: [], falsified_by: [] }), ...extra });

test("an undecided verdict says what it lacks, in the API's order; the drawdown tip names the years without a reading (20261114-12)", () => {
  assert.deepEqual(h.missingWords(["veto 2022", "veto 2023", "control", "holdout"]),
    ["the 2022 veto year", "the 2023 veto year", "the control run", "a countable holdout"]);
  assert.deepEqual(h.missingWords(["something new"]), ["something new"], "a name the page does not know shows as it came");
  assert.deepEqual(h.missingWords(undefined), [], "a server before the field");
  assert.deepEqual(h.missingYears(["veto 2022", "control"]), ["the 2022 veto year"]);
  assert.equal(h.listed(["a"]), "a");
  assert.equal(h.listed(["a", "b", "c"]), "a, b and c");
  const year = summary({ missing: ["veto 2022", "control"] });
  assert.equal(h.combinedTip(year), "Undecided: no reading of the 2022 veto year and the control run. A verdict needs every reading it is defined on, unless a drawdown surprise already falsifies it");
  assert.equal(h.drawdownTip(year), "No segment read. Not read yet: the 2022 veto year");
  assert.match(h.sharpeTip(year), /^Not read: the Sharpe rule pools every whole veto year and the holdout/);
  assert.equal(h.powerTip(year), null, "no power before the pooled days are known");
  const control = summary({ missing: ["control"] });
  assert.match(h.combinedTip(control), /no reading of the control run/);
});

test("the drawdown tip names each segment and the years read in no verdict; a cell names its segment's other trials (#4179)", () => {
  const read = summary({ falsification: falsification(), veto: { whole_years: 2, uncovered: ["2019-10", "2020-10"] } });
  assert.equal(h.drawdownTip(read), "A drawdown surprise on the 2020 veto year: deeper than 99% of same-length paths drawn from the development run. "
    + "Daily-close drawdowns: the 2020 veto year 50.0% (limit 30.0%); the holdout 10.0% (limit 30.0%). Not read: 2019-10 and 2020-10, which this participant's data does not cover whole");
  assert.match(h.drawdownTip(summary({ falsification: falsification({ drawdowns: [{ segment: "holdout", days: 400, drawdown: 0.1, limit: 0.3, surprise: false }] }) })),
    /^No drawdown surprise: every segment read within 99%.*the holdout 10\.0% \(limit 30\.0%\)$/, "nothing uncovered: the readings alone");
  assert.equal(h.supersededWords(cell("veto", "2020", 0.1, 0.1, { superseded: [7, 9] })), "Other trials of this segment: 7 and 9, kept in the ledger");
  assert.equal(h.supersededWords(cell("holdout", "holdout", 0.1, 0.1, { superseded: [4] })), "Other trial of this segment: 4, kept in the ledger", "an earlier or a later one: the words say neither");
  assert.equal(h.supersededWords(cell("veto", "2020", 0.1, 0.1, { superseded: [] })), null);
  assert.equal(h.supersededWords(cell("development", "development")), null, "the research run carries none");
});

test("a decided verdict says what it read and what falsified it; the Sharpe and power tips", () => {
  assert.equal(h.combinedTip(summary({ state: "unfalsified", judged_on: "holdout" })),
    "Not falsified on the holdout alone: no whole veto year counts. The test only rejects what clearly broke; it does not accept a candidate");
  assert.match(h.combinedTip(summary({ state: "unfalsified", judged_on: "veto and holdout" })), /^Not falsified on the veto years and the holdout\./);
  assert.equal(h.combinedTip(summary()), "Nothing countable to judge");
  assert.equal(h.combinedTip(summary({ state: "falsified", judged_on: "veto and holdout", falsification: falsification() })),
    "Falsified by the Sharpe bound and a drawdown surprise on the 2020 veto year (judged on the veto years and the holdout)");
  // #3895: a drawdown surprise decides, whatever is missing.
  assert.equal(h.combinedTip(summary({ state: "falsified", judged_on: "veto", missing: ["holdout"],
                                       falsification: falsification({ sharpe_upper: null, falsified_by: ["drawdown veto 2020"] }) })),
    "Falsified by a drawdown surprise on the 2020 veto year (judged on the veto years), which no reading of a countable holdout can change");
  const read = summary({ falsification: falsification() });
  assert.equal(h.sharpeTip(read), "The one-sided 95% upper bound of the annual Sharpe ratio over 730 pooled days of the whole veto years and the holdout (block bootstrap): below zero, so falsified");
  assert.match(h.powerTip(read), /^Over 730 pooled days the Sharpe rule falsifies a strategy whose true annual Sharpe ratio is 1 0\.11% of the time, and one whose ratio is 0 5\.0% of the time \(normal approximation\)/);
});

test("the picked replay's way on: nothing with nothing picked; Validate only when its row's verdict does not falsify it", () => {
  const meets = row(1, [cell("holdout", "holdout", 0.4, 0.1, { trial_id: 11 })], {}, {}, { state: "unfalsified" });
  const misses = row(2, [cell("holdout", "holdout", 0.4, 0.1, { trial_id: 12 })]);
  const undecided = { ...row(3, []), summary: decided({}, {}, { state: "undecided" }) }, unreproduced = { ...row(4, []), summary: null };
  const lines = [{ ...line([meets, misses, undecided, unreproduced]), line: "momentum" }];
  assert.equal(h.pickedWay(lines, { version: null, trial: null }), null);
  assert.equal(h.pickedWay(lines, { version: "c@1", trial: null }), null, "Details shows no trial of it");
  assert.equal(h.pickedWay(lines, { version: "other@1", trial: 1 }), null, "not a participant on the page");
  assert.deepEqual(h.pickedWay(lines, { version: "c@1", trial: 11 }), { line: "momentum", version: "c@1", validate: true });
  assert.equal(h.pickedWay(lines, { version: "c@2", trial: 12 }).validate, false);
  assert.equal(h.pickedWay(lines, { version: "c@3", trial: 1 }).validate, false, "an undecided verdict is not an unfalsified one");
  assert.equal(h.pickedWay(lines, { version: "c@4", trial: 1 }).validate, false, "a control that differs has no verdict");
});

test("Validate is offered only when no line's closing test falsifies the same source (#4173)", () => {
  const passes = row(1, [cell("holdout", "holdout", 0.4, 0.1, { trial_id: 11 })], {}, {}, { state: "unfalsified" });
  const elsewhere = (state) => ({ ...line([{ ...row(5, []), source_sha256: "s1", candidate: "c@1", summary: decided({}, {}, { state }) }]), line: "strict" });
  const way = (other) => h.pickedWay([{ ...line([passes]), line: "momentum" }, other], { version: "c@1", trial: 11 });
  assert.deepEqual(way(elsewhere("falsified")), { line: "momentum", version: "c@1", validate: false }, "another line falsified it");
  assert.equal(way(elsewhere("unfalsified")).validate, true, "neither line falsified it");
  assert.equal(way(elsewhere("undecided")).validate, true, "another line leaving it undecided does not falsify it");
  assert.equal(way(line([])).validate, true, "a line that did not test it");
});

test("Validate's message names the line and the version and asks the Agent to register out-of-sample validation", () => {
  const ask = h.validationAsk("momentum", "mom@3");
  assert.equal(ask, "On the Line-close history page I picked mom@3 of line momentum: its closing history test did not falsify it. "
    + "I want to register out-of-sample validation for it. Read its verdict in `research history`, then propose a window rule and universe.");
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
  assert.deepEqual(["development", "Median", "Sharpe UB", "2021", "Verdict"].map((c) => h.headerOrder(c, "sharpe_365")),
    ["development", "median", "sharpe_upper", null, null]);
});
