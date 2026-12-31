// The History page's model (model/history.ts, historyReading.ts, historyLine.ts): each line's own columns, cells by
// column, the colour steps, the hidden rows, the orders, the verdict groups and the leading participant, the common
// name prefix and the closing rule's gates.
import assert from "node:assert/strict";
import { test } from "node:test";
import { namespace } from "./load.mjs";

const h = await namespace("model/history.ts", { sources: ["model/heat", "model/historyReading", "lib/format", "lib/time"], packages: [] });
const hr = await namespace("model/historyReading.ts", { sources: ["lib/format", "lib/time"], packages: [] });
const hl = await namespace("model/historyLine.ts", { sources: ["model/history", "model/heat", "model/historyReading", "lib/format", "lib/time"], packages: [] });
const cell = (kind, label, annual = 0.1, dd = 0.1, extra = {}) => ({ trial_id: 1, kind, label, trade_start: "", trade_end: "", status: "passed",
  whole_year: kind === "veto", short: false, measures: { annual_return: annual, mark_max_drawdown: dd, sharpe_365: 1, cycles: 3, plan_win_rate: 0.5, worst_day_return: -0.02 }, ...extra });
// A summary as report/history.py's _summary gives it: a decided verdict, its development gate passed.
const decided = (veto = {}, holdout = {}, extra = {}) => ({
  development: { deflated_sharpe: 0.8, passes: true },
  veto: { whole_years: 3, profitable_years: 2, losing_years: 1, median_annual_return: 0.1, worst_annual_return: -0.1, worst_mark_max_drawdown: 0.15,
          worst_day_return: -0.05, passes: false, ...veto },
  holdout: { annual_return: 0.1, mark_max_drawdown: 0.1, worst_day_return: -0.03, passes: false, deflated_sharpe: 0.4, deflated_sharpe_with_prior_trials: 0.3, ...holdout },
  passes: false, judged_on: "veto and holdout", missing: [], ...extra });
const row = (run, cells, veto = {}, holdout = {}, extra = {}) => ({ source_sha256: `s${run}`, candidate: `c@${run}`, run,
  development: cell("development", "development"), cells, control_reproduces: true, summary: decided(veto, holdout, extra) });
const line = (rows) => ({ line: "l", closed: true, dev_start: "", dev_end: "", participants: rows.length, research_trials: 9, rows });

test("each line has its own columns: its veto years, development, holdout, its holdout years, forward only when some row has it", () => {
  const part = cell("veto", "2019-10", 0.1, 0.1, { whole_year: false, trade_start: "2020-02-03T00:00:00" });
  const a = line([row(1, [part, cell("veto", "2020-10"), cell("holdout", "holdout", 0.1, 0.1, { trade_start: "2024-10-01", trade_end: "2026-10-01" })])]);
  const cols = hl.lineColumns({ ...a, dev_start: "2021-10-01", dev_end: "2024-10-01" });
  assert.deepEqual(cols.map((c) => c.id), ["veto-2019-10", "veto-2020-10", "development", "holdout"], "no forward, no holdout years: not drawn");
  assert.deepEqual(cols.map((c) => c.sub), ["from 2020-02", "whole year", "to 2024-10", "to 2026-10"]);
  const [r] = a.rows;
  assert.equal(hl.cellAt(r, cols[1]).label, "2020-10");
  assert.equal(hl.cellAt(r, cols[2]).kind, "development");
  assert.equal(hl.cellAt(row(2, []), cols[0]), null, "a year the row has no run of");
  const b = line([row(1, [cell("forward", "forward")]), row(2, [cell("holdout", "holdout", 0.1, 0.1, { years: [{ label: "2024-10", days: 365, annual_return: 0.1, close_drawdown: 0.1 }] })])]);
  assert.deepEqual(hl.lineColumns(b).map((c) => c.id), ["development", "holdout", "holdout-1", "forward"]);
  const texts = { name: 11, note: 14 }, left = hl.widths(cols.length, texts).left, held = left.reduce((x, y) => x + y, 0);
  assert.equal(left.length, 8);
  assert.deepEqual(hl.widths(cols.length, { name: 40, note: 14 }).left.slice(1), left.slice(1), "a long name widens its own column alone");
  assert.ok(hl.widths(cols.length, { name: 40, note: 14 }).left[0] > left[0]);
  assert.deepEqual(hl.widths(cols.length, texts, held + 4 * 130), { left, slot: 130, pinned: true }, "the slots share the width left over; the others keep theirs");
  assert.deepEqual(hl.widths(cols.length, texts, held + 250), { left, slot: 108, pinned: true }, "too little room for every slot: they keep their width and scroll");
  assert.deepEqual(hl.widths(cols.length, texts, held + 100), { left, slot: 108, pinned: false }, "no room for two slots beside the readings: the whole table scrolls");
  assert.equal(hl.widths(cols.length, texts, 9000).slot, 168, "capped: the table stops short");
  const slots = hl.pageSlots([{ ...a, dev_start: "2021-10-01", dev_end: "2024-10-01" }, b]);
  assert.deepEqual(hl.slotted(b, slots).map((c) => `${c.id}${c.none ? "?" : ""}`), ["veto-none-0?", "veto-none-1?", "development", "holdout", "holdout-1", "forward"],
    "a line without veto years keeps their slots empty, so its development period sits where the other line's does");
  assert.deepEqual(hl.slotted({ ...a, dev_start: "2021-10-01", dev_end: "2024-10-01" }, slots).map((c) => `${c.id}${c.none ? "?" : ""}`),
    ["veto-2019-10", "veto-2020-10", "development", "holdout", "holdout-1?", "forward?"], "a segment the line lacks: an empty slot, not a shift");
});

test("the participants' common prefix stops at its last underscore and never strips a name to nothing", () => {
  assert.equal(hl.commonPrefix(["cs_funding_carry_ts_a03_f5e@1", "cs_funding_carry_ts_f5e_s118@1", "cs_funding_carry_lo_s30@2"]), "cs_funding_carry_");
  assert.equal(hl.commonPrefix(["cs_vol_managed_momentum@23", "cs_vol_managed_momentum@24"]), "cs_vol_managed_");
  assert.equal(hl.commonPrefix(["alpha@1", "alpha@2"]), "", "no underscore: nothing stripped");
  assert.equal(hl.commonPrefix(["a_b@1", null, "c_d@2"]), "");
  assert.equal(hl.commonPrefix([]), "");
  assert.equal(hl.shortName({ ...row(1, []), candidate: "cs_vol_managed_momentum@32" }, "cs_vol_managed_"), "momentum@32");
  assert.equal(hl.shortName({ ...row(1, []), candidate: null, source_sha256: "abcdef0123456789" }, "cs_"), "abcdef012345");
});

test("each part's gate reads the closing rule's value and verdict; its readings stand alone and judge nothing", () => {
  assert.equal(hl.pctTo(-0.0971, 1), "−9.7%");
  const v = hl.partGate(row(1, [], { worst_annual_return: -0.034, passes: false }), "veto");
  assert.deepEqual(v, { value: -0.034, ok: false }, "the veto gate reads the worst whole year");
  assert.deepEqual(hl.partGate(row(1, [], {}, { deflated_sharpe_with_prior_trials: 0.62, passes: true }), "holdout"), { value: 0.62, ok: true },
    "the holdout gate reads the deflated Sharpe with prior trials");
  assert.deepEqual(hl.partGate(row(1, [], {}, { deflated_sharpe_with_prior_trials: null, passes: null }), "holdout"), { value: null, ok: null }, "no deflated Sharpe: undecided");
  // cs-ctrend-ranker's mom4w@2: a veto drawdown of 26.5% with no median return read still shows
  assert.deepEqual(hl.partReadings(row(1, [], { median_annual_return: null, worst_mark_max_drawdown: 0.265 }), "veto"), { ret: null, dd: 0.265, day: -0.05 });
  assert.deepEqual(hl.partReadings(row(1, [], {}, { annual_return: 0.21, mark_max_drawdown: 0.19 }), "holdout"), { ret: 0.21, dd: 0.19, day: -0.03 });
  assert.equal(hl.partGate({ ...row(1, []), summary: null }, "veto"), null);
  assert.deepEqual(hl.partReadings({ ...row(1, []), summary: null }, "veto"), { ret: null, dd: null, day: null });
  const shortYears = row(1, [cell("veto", "2019-10", 0.1, 0.265, { whole_year: true, short: true })], { passes: true });
  assert.deepEqual(hl.partReading(shortYears, "veto"), { fails: [], passes: true, why: "short years" }, "a short whole year is judged on nothing");
});

test("a cell without measures reads Invalid or No run, never Running: an interrupted run's status stays null (#4179)", () => {
  assert.equal(h.unreadLabel(cell("veto", "2020", 0, 0, { status: "invalid", measures: undefined })), "Invalid");
  assert.equal(h.unreadLabel(cell("veto", "2020", 0, 0, { status: "invalid", untradable: true, measures: undefined })), "No warm-up", "no contract held the declared warm-up (#5437)");
  assert.equal(h.unreadLabel(cell("holdout", "holdout", 0, 0, { status: null, measures: undefined })), "No run");
});

test("the star is report/history.py's own judgment of a segment a verdict reads, never one the page makes", () => {
  assert.equal(h.passesGate(cell("veto", "2020", 0.35, 0.15, { passes: true })), true);
  assert.equal(h.passesGate(cell("veto", "2020", -0.05, 0.25, { passes: false })), false);
  assert.equal(h.passesGate(cell("development", "development", 0.35, 0.15)), false, "no verdict reads the development run, whatever it reads");
  assert.equal(h.passesGate(cell("holdout", "holdout", 0.35, 0.15, { passes: null })), false, "a holdout whose deflated Sharpe cannot be computed");
  assert.equal(h.passesGate(null), false);
});

test("a cut holdout counts in no verdict: no star, and the holdout Sharpe order passes over it (#4171)", () => {
  const cut = cell("holdout", "holdout", 0.35, 0.15, { cut: true });
  assert.equal(h.passesGate(cut), false, "the market ended before the planned holdout: read in no verdict");
  assert.deepEqual([cut, { ...cut, short: true }, { ...cut, cut: false }, cell("veto", "2020")].map(h.counted), [false, false, true, true]);
  const held = (run, sharpe, extra) => row(run, [cell("holdout", "holdout", 0.1, 0.1, { ...extra, measures: { annual_return: 0.1, mark_max_drawdown: 0.1,
    sharpe_365: sharpe, cycles: 3, plan_win_rate: 0.5 } })]);
  const a = held(1, 3, { cut: true }), b = held(2, 1, {}), c = held(3, 2, { short: true });
  assert.deepEqual(h.ordered([a, b, c], "holdout_sharpe").map((r) => r.run), [2, 1, 3], "a cut or short holdout's Sharpe sorts as unknown");
});

test("returns colour by sign and size; rows with no edge hide; orders put unknowns last", () => {
  assert.deepEqual([-0.5, -0.2, -0.05, 0.01, 0.05, 0.2, 0.5, null].map(h.returnStep), [-3, -2, -1, 0, 1, 2, 3, null]);
  assert.deepEqual(h.RETURN_RANGES, ["below −40%", "−40% to −15%", "−15% to −2%", "−2% to +2%", "+2% to +15%", "+15% to +40%", "above +40%"]);
  const a = row(1, [], { median_annual_return: 0 }), b = row(2, [], { median_annual_return: 0.4 }), c = { ...row(3, []), summary: null };
  assert.deepEqual([a, b, c].map(h.noEdge), [false, false, false], "a holdout that made money keeps a row; a row whose control differs has no summary");
  assert.deepEqual(h.ordered([a, b, c], "median").map((r) => r.run), [2, 1, 3]);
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
  assert.equal(h.cause(row(1, [], { whole_years: 0, median_annual_return: null }, { annual_return: 0.1 }, { missing: ["veto 2022"] })), "other", "a planned year has not run");
  assert.equal(of(0.2, 0.1, 0), "other", "a flat holdout");
  assert.equal(h.cause({ ...row(1, []), summary: null }), "other", "no summary");
});

test("a row hides only when the verdict rejects it and neither the veto years nor the holdout made money (20261120-02)", () => {
  const hidden = (...args) => h.noEdge(row(1, [], ...args));
  assert.equal(hidden({ median_annual_return: 0 }, { annual_return: -0.05 }), true);
  assert.equal(hidden({ median_annual_return: -0.1 }, { annual_return: 0.2 }), false, "a positive holdout is not hidden");
  assert.equal(hidden({ median_annual_return: 0.05 }, { annual_return: -0.2 }), false, "positive veto years are not hidden");
  assert.equal(hidden({ whole_years: 0, profitable_years: 0, losing_years: 0, median_annual_return: null, worst_annual_return: null, worst_mark_max_drawdown: null,
                        worst_day_return: null, passes: null }, { annual_return: -0.1 }, { judged_on: "holdout" }), true,
    "with no whole veto year the holdout alone decides");
  assert.equal(hidden({ median_annual_return: -0.1, passes: null }, { annual_return: -0.1 }, { passes: null, judged_on: null, missing: ["veto 2022"] }),
    false, "an undecided row is not rejected, so not hidden");
  assert.equal(hidden({ median_annual_return: -0.1 }, { annual_return: -0.1 }, { passes: true }), false, "a verdict that passes is never hidden");
});

test("the holdout's earlier searches: a count when the API gave one, zero is a count, no field is unknown", () => {
  const shared = { ...line([]), holdout_prior_trials: { trials: 185, instruments: ["BTCUSDT"], by_line: [
    { line: "rsi-twin", purpose: "history", trials: 2 }, { line: null, purpose: "explore", trials: 1 }],
    earlier_lines: [{ line: "v0.8", trials: 182 }], carried_looks: { lines: [{ line: "v0.7", trials: 90 }, { line: "v0.8", trials: 1401 }], note: "none of v0.4" } } };
  assert.equal(h.priorTrials(shared), 185);
  assert.deepEqual(h.priorGroups(shared), ["rsi-twin, history: 2 trials", "no line, explore: 1 trial", "ledger of v0.8: 182 trials"]);
  const none = { ...line([]), holdout_prior_trials: { trials: 0, instruments: ["BTCUSDT"], by_line: [], earlier_lines: [], carried_looks: { lines: [], note: "none of v0.8" } } };
  assert.equal(h.priorTrials(none), 0, "none counted here, not unknown");
  assert.deepEqual(h.priorGroups(none), []);
  assert.deepEqual(h.carriedWords(shared), ["This ledger was given the looks of v0.7, v0.8", "Note: none of v0.4"], "whether they overlap or not");
  assert.deepEqual(h.carriedWords(none), ["Note: none of v0.8"]);
  assert.equal(h.priorTrials({ ...line([]), holdout_prior_trials: null }), null, "before the line's first research trial");
  assert.equal(h.priorTrials(line([])), null, "a server that does not send it");
  assert.deepEqual(h.priorGroups(line([])), []);
});

const summary = (extra = {}) => ({ veto: { whole_years: 2 }, holdout: {}, passes: null, judged_on: null, missing: [], ...extra });

test("an undecided verdict says what it lacks, in the API's order; the veto tip names the years without a reading (20261114-12)", () => {
  assert.deepEqual(h.missingWords(["development deflated Sharpe", "veto 2022", "veto 2023", "control", "holdout", "other holdouts", "holdout deflated Sharpe"]),
    ["the development run's deflated Sharpe", "the 2022 veto year", "the 2023 veto year", "the control run", "a countable holdout", "the other candidates' holdouts", "the holdout's deflated Sharpe"]);
  assert.deepEqual(h.missingWords(["something new"]), ["something new"], "a name the page does not know shows as it came");
  assert.deepEqual(h.missingYears(["veto 2022", "control"]), ["the 2022 veto year"]);
  assert.equal(h.listed(["a"]), "a");
  assert.equal(h.listed(["a", "b", "c"]), "a, b and c");
  const year = summary({ missing: ["veto 2022", "control"] });
  assert.equal(h.combinedTip(year), "Undecided: no reading of the 2022 veto year and the control run. A verdict needs every reading it is defined on, unless a part already fails");
  assert.equal(h.vetoTip(year), "No verdict: no readings for the 2022 veto year, so the veto years are not judged");
  const control = summary({ missing: ["control"] });
  assert.match(h.combinedTip(control), /no reading of the control run/);
  assert.match(h.vetoTip(control), /^Every whole veto year's annual return at least 0/, "its years are read: the veto rule stands");
});

test("the veto tip names the years read in no verdict; a cell names its segment's other trials (#4179)", () => {
  assert.equal(h.vetoTip(summary({ veto: { whole_years: 2, uncovered: ["2019-10", "2020-10"] } })),
    "Every whole veto year's annual return at least 0; equity at zero counts as -100%, drawdowns are otherwise readings only. Not read: 2019-10 and 2020-10, which this participant's data does not cover whole or long enough for its warm-up");
  assert.match(h.vetoTip(summary({ veto: { whole_years: 2, uncovered: [] } })), /readings only$/, "nothing uncovered: the rule alone");
  assert.equal(h.supersededWords(cell("veto", "2020", 0.1, 0.1, { superseded: [7, 9] })), "Other trials of this segment: 7 and 9, kept in the ledger");
  assert.equal(h.supersededWords(cell("holdout", "holdout", 0.1, 0.1, { superseded: [4] })), "Other trial of this segment: 4, kept in the ledger", "an earlier or a later one: the words say neither");
  assert.equal(h.supersededWords(cell("veto", "2020", 0.1, 0.1, { superseded: [] })), null);
  assert.equal(h.supersededWords(cell("development", "development")), null, "the research run carries none");
});

test("a decided verdict keeps its tips; a failing part decides whatever is missing", () => {
  assert.equal(h.combinedTip(summary({ veto: { whole_years: 0 }, passes: true, judged_on: "development and holdout" })),
    "On the development gate and the holdout: no whole veto year counts");
  assert.equal(h.combinedTip(summary({ passes: true, judged_on: "development and veto and holdout" })), "On the development gate, the veto years and the holdout");
  assert.equal(h.combinedTip(summary({ passes: false, judged_on: "development" })), "Fails the closing rule on the development gate");
  assert.equal(h.combinedTip(summary()), "Nothing countable to judge");
  // #3895: a failing part decides, whatever is missing.
  assert.equal(h.combinedTip(summary({ passes: false, judged_on: "holdout", missing: ["veto 2021-01"] })),
    "Fails the closing rule on the holdout, which no reading of the 2021-01 veto year can change");
  assert.equal(h.combinedTip(summary({ passes: false, judged_on: "veto", missing: ["holdout"] })),
    "Fails the closing rule on the veto years, which no reading of a countable holdout can change");
  assert.match(h.combinedTip(summary({ missing: ["holdout deflated Sharpe"] })), /^Undecided: no reading of the holdout's deflated Sharpe/);
  assert.equal(h.vetoTip(summary({ veto: { whole_years: 0 } })), "No whole veto year to judge");
  assert.equal(h.vetoTip(summary({ veto: { whole_years: 1, passes: false }, missing: ["veto 2019-10"] })),
    "Fails: a whole veto year read lost money, which no reading of the 2019-10 veto year can change", "#4072");
});

test("the picked replay's way on: its version when Details shows one of its trials on the page, else nothing", () => {
  const passes = row(1, [cell("holdout", "holdout", 0.4, 0.1, { trial_id: 11 })], {}, {}, { passes: true });
  const lines = [{ ...line([passes]), line: "momentum" }];
  assert.equal(h.pickedWay(lines, { version: null, trial: null }), null);
  assert.equal(h.pickedWay(lines, { version: "c@1", trial: null }), null, "Details shows no trial of it");
  assert.equal(h.pickedWay(lines, { version: "other@1", trial: 1 }), null, "not a participant on the page");
  assert.equal(h.pickedWay(lines, { version: "c@1", trial: 11 }), "c@1");
});

test("a cell's colour follows the measure shown", () => {
  const m = cell("veto", "2020", 0.5, 0.35).measures;
  assert.equal(h.metricStep("annual_return", m), 3, "a 50% year is the brightest up");
  assert.equal(h.metricStep("mark_max_drawdown", m), -3, "the same year's 35% drawdown is the deepest down, not its return's colour");
  assert.deepEqual([0.02, 0.1, 0.2, 0.3].map((dd) => h.metricStep("mark_max_drawdown", { ...m, mark_max_drawdown: dd })), [0, -1, -2, -3]);
  assert.deepEqual([-2.5, 0.1, 1.2, null].map((s) => h.metricStep("sharpe_365", { ...m, sharpe_365: s })), [-3, 0, 2, null]);
  assert.match(h.colourWords("mark_max_drawdown"), /^max drawdown/);
});

test("an invalid cell names its cause; a failing part says what it fails on; rows sort by verdict, then holdout deflated Sharpe", () => {
  const causes = [undefined, [], ["UNPROTECTED_POSITION"], ["FILL_ABOVE_BAR_VOLUME", "UNPROTECTED_POSITION"], ["NEW_CODE"], ["INTEGRITY_REPORTED_FAILED", "RUNNER_INTEGRITY_FAILED"]];
  assert.deepEqual(causes.map(hr.causeWord), ["Invalid", "Invalid", "No stop", "Fill > volume + No stop", "NEW_CODE", "Integrity"]);
  assert.deepEqual(causes.map(hr.tileCause), ["", "", "No stop", "both", "NEW_CODE", "Integrity"], "a tile's word is narrow");
  assert.equal(hr.tileCause(["FILL_ABOVE_BAR_VOLUME"]), "Fill>volume");
  const holdoutOnly = row(1, [], { passes: true, losing_years: 0 }, { deflated_sharpe_with_prior_trials: 0.31, passes: false });
  const both = row(2, [], { passes: false, losing_years: 2, worst_annual_return: -0.084 }, { deflated_sharpe_with_prior_trials: 0.12, passes: false });
  const words = (r) => hr.failures(r).map((f) => f.words);
  assert.deepEqual(words(holdoutOnly), ["Holdout DSR 0.31 < 0.50"]);
  assert.deepEqual(words(both), ["Veto 2 losing years, worst \u22128.40%", "Holdout DSR 0.12 < 0.50"]);
  assert.deepEqual(words({ ...holdoutOnly, summary: { ...holdoutOnly.summary, passes: null } }), ["Holdout DSR 0.31 < 0.50"], "a failing part shows while the verdict waits");
  assert.deepEqual(hr.failures(row(5, [], { passes: true }, { passes: null, deflated_sharpe_with_prior_trials: null })), [], "an undecided part names nothing");
  const dev = row(7, [], { passes: true }, { passes: true }, { development: { deflated_sharpe: 0.07, passes: false }, judged_on: "development" });
  assert.deepEqual([words(dev), hl.verdictNote(dev)], [["Development DSR 0.07 < 0.50"], "dev"], "#6378: the development gate alone fails a row");
  const low = row(3, [], {}, { deflated_sharpe_with_prior_trials: -0.2 }), none = { ...row(4, []), summary: null };
  const unknown = row(6, [], {}, { deflated_sharpe_with_prior_trials: null });
  assert.deepEqual(h.ordered([low, none, unknown, both, holdoutOnly], "verdict").map((r) => r.run), [1, 2, 3, 6, 4], "highest deflated Sharpe first, none read last");
  const waiting = row(8, [], {}, {}, { passes: null }), passes = row(9, [], {}, { deflated_sharpe_with_prior_trials: 0.1 }, { passes: true });
  assert.deepEqual(h.ordered([waiting, passes], "verdict").map((r) => r.run), [9, 8], "a passing row comes before an undecided one");
});

test("the holdout's years get their own columns, the verdicts are counted, and the year tiles read the command's years", () => {
  const years = [{ label: "2024-10", days: 365, annual_return: 0.5, close_drawdown: 0.09 }, { label: "2025-10", days: 365, annual_return: -0.05, close_drawdown: 0.16 }];
  const a = line([row(1, [cell("holdout", "holdout", 0.2, 0.19, { years })], {}, {}, { passes: true }), row(2, [cell("holdout", "holdout")]), { ...row(3, []), summary: null }]);
  assert.deepEqual(hl.lineColumns(a).map((c) => c.id), ["development", "holdout", "holdout-1", "holdout-2"]);
  assert.deepEqual(hl.lineColumns(line([row(2, [cell("holdout", "holdout")])])).map((c) => c.id), ["development", "holdout"], "no years, no year columns");
  assert.equal(hr.holdoutYear(a.rows[0], 1).annual_return, -0.05);
  assert.equal(hr.holdoutYear(a.rows[1], 0), null);
  assert.deepEqual(hr.verdictCounts(a), { passes: 1, fails: 1, undecided: 1 });
});

test("the verdict order groups by verdict first, so a row with an invalid holdout never passes one judged on both in the table", () => {
  // Undecided: only the veto years read (the holdout invalid).
  const halfRead = row(1, [cell("holdout", "holdout", 0, 0, { status: "invalid", measures: undefined, causes: ["UNPROTECTED_POSITION"] })],
    { passes: false }, { annual_return: null, mark_max_drawdown: null, passes: null, deflated_sharpe: null, deflated_sharpe_with_prior_trials: null },
    { passes: false, judged_on: "veto", missing: ["control", "holdout"] });
  // Fails: both read, its holdout's deflated Sharpe 0.3.
  const bothRead = row(2, []);
  const passes = row(3, [], { passes: true }, { passes: true }, { passes: true });
  const voided = { ...row(4, []), summary: null };
  assert.deepEqual(h.ordered([voided, halfRead, bothRead, passes], "verdict").map((r) => r.run), [3, 2, 1, 4]);
  const l = line([voided, halfRead, bothRead]);
  assert.equal(hl.leading(l).run, 2, "the leading pick: a row judged on both parts beats one already failing with fewer read");
  assert.equal(hl.leading({ ...l, rows: [voided, halfRead] }).run, 1);
  assert.equal(hl.leading({ ...l, rows: [voided] }), null);
});

test("rows order by verdict (passes, fails, undecided), keeping their order within each", () => {
  const miss = row(1, []), meets = row(2, [], {}, {}, { passes: true, judged_on: "development and veto and holdout" });
  const waits = row(3, [], {}, {}, { passes: null, missing: ["control", "holdout"] }), waits2 = row(4, [], {}, {}, { passes: null, missing: ["control"] });
  const waits3 = row(5, [], {}, {}, { passes: null, missing: ["veto 2019-10", "control", "holdout deflated Sharpe"] }), voided = { ...row(6, []), summary: null };
  const gs = hl.groups([waits, miss, meets, waits2, waits3, voided]);
  assert.deepEqual(gs.map((g) => [g.verdict, g.rows.map((r) => r.run)]), [[true, [2]], [false, [1]], [null, [3, 4, 5, 6]]]);
  assert.deepEqual(hl.groups([miss]).map((g) => g.verdict), [false], "a group without rows is left out");
  assert.deepEqual([miss, meets, waits3, voided].map(hl.verdictNote), ["veto, holdout", "dev + veto + holdout", "veto, control, holdout DSR", "control replay differs"]);
});

test("a column's invalid runs and their causes, and why a part of a row is not judged", () => {
  const bad = (causes) => cell("holdout", "holdout", 0, 0, { status: "invalid", measures: undefined, causes });
  const l = line([row(1, [bad(["UNPROTECTED_POSITION"])]), row(2, [bad(["UNPROTECTED_POSITION", "FILL_ABOVE_BAR_VOLUME"])]), row(3, [cell("holdout", "holdout")]),
                  row(4, [cell("holdout", "holdout", 0, 0, { status: "invalid", untradable: true, measures: undefined })])]);
  const [, holdout] = hl.lineColumns(l);
  assert.deepEqual(hl.invalidAt(l, holdout), { count: 3, causes: [["No stop", 2], ["Fill > volume", 1], ["No warm-up", 1]] }, "a run with nothing to trade yet counts as the replay count does, by its tile's word");
  assert.deepEqual(hl.unjudged(l.rows[1], "holdout"), { word: "invalid", causes: ["No stop", "Fill > volume"] });
  assert.equal(hl.unjudged(row(5, [cell("holdout", "holdout", 0, 0, { status: null, measures: undefined })]), "holdout").word, "not run yet");
  assert.equal(hl.unjudged(row(6, []), "holdout").word, "not replayed yet");
  assert.deepEqual(hl.invalidElsewhere(l, l.rows[2], "holdout").map((x) => [x.row.run, x.causes]), [[1, ["No stop"]], [2, ["No stop", "Fill > volume"]]],
    "the others with an invalid holdout, not one with nothing to trade");
  assert.deepEqual(hl.invalidElsewhere(l, l.rows[0], "holdout").map((x) => x.row.run), [2], "the closest one itself is not counted");
  const r = row(7, [], { losing_years: 1, worst_annual_return: -0.05 }, { annual_return: null, mark_max_drawdown: null, passes: null });
  assert.deepEqual(hl.partReading(r, "veto").fails.map((f) => f.words), ["Veto 1 losing year, worst \u22125.00%"]);
  assert.equal(hl.partReading(r, "holdout").why, "not replayed yet");
  assert.deepEqual(hl.partReading(row(8, [], { passes: true }), "veto"), { fails: [], passes: true, why: null });
  const noDsr = row(9, [cell("holdout", "holdout")], {}, { passes: null, deflated_sharpe_with_prior_trials: null }, { passes: null, missing: ["holdout deflated Sharpe"] });
  assert.equal(hl.partReading(noDsr, "holdout").why, "no deflated Sharpe", "a countable holdout whose deflated Sharpe cannot be computed");
  noDsr.summary.holdout.mark_max_drawdown = 1;
  assert.equal(hl.partReading(noDsr, "holdout").why, "equity reached zero", "#6476");
  const early = row(10, [cell("holdout", "holdout")], {}, { passes: null, deflated_sharpe_with_prior_trials: null }, { passes: null, missing: ["other holdouts"] });
  assert.equal(hl.partReading(early, "holdout").why, "waits for other holdouts", "another candidate's holdout has no run");
});

test("the rows the filters hide are counted for the line, whole groups included", () => {
  assert.equal(hl.hiddenWords({ passes: 0, fails: 2, undecided: 0 }), "2 rows hidden by the filters: 2 fail");
  assert.equal(hl.hiddenWords({ passes: 0, fails: 1, undecided: 3 }), "4 rows hidden by the filters: 1 fail · 3 undecided");
  assert.equal(hl.hiddenWords({ passes: 0, fails: 0, undecided: 0 }), "");
  const edgeless = row(1, [], { median_annual_return: -0.1 }, { annual_return: -0.1 }), kept = row(2, [], {}, {}, { passes: null, missing: ["control"] });
  const l = line([edgeless, kept]), listed = l.rows.filter((r) => !h.noEdge(r));
  assert.deepEqual(hl.groups(listed).map((g) => g.verdict), [null], "the failing group is gone with its only row");
  assert.deepEqual(hr.verdictCounts({ ...l, rows: l.rows.filter(h.noEdge) }), { passes: 0, fails: 1, undecided: 0 }, "still counted for the line");
});

test("leading: a passing row, then an undecided one with nothing failing, then the rows read on most parts", () => {
  const fail = row(1, [], { passes: true }, { passes: false, deflated_sharpe_with_prior_trials: 0.4 });
  const open = row(2, [], { passes: true }, { annual_return: null, mark_max_drawdown: null, passes: null, deflated_sharpe_with_prior_trials: null },
    { passes: null, missing: ["holdout"] });
  const failingWaiting = row(3, [], { passes: false }, { annual_return: null, mark_max_drawdown: null, passes: null, deflated_sharpe_with_prior_trials: null },
    { passes: false, judged_on: "veto", missing: ["control", "holdout"] });
  const l = line([failingWaiting, fail, open]);
  assert.equal(hl.leading(l).run, 2, "nothing failing yet: it may still pass, so it leads any failing row");
  assert.equal(hl.leading(l, [failingWaiting, fail]).run, 1, "a row read on both parts comes before one already failing with fewer read");
  assert.equal(hl.leading({ ...l, rows: [...l.rows, row(4, [], {}, {}, { passes: true })] }).run, 4);
  assert.deepEqual(hl.groups(h.ordered(l.rows, "verdict")).map((g) => g.verdict), [false, null], "the table keeps Fails before Undecided");
});

test("a row with no whole veto year: not judged for that, and judged on the holdout alone", () => {
  const part = cell("veto", "2021-01", 0.1, 0.1, { whole_year: false });
  const r = row(1, [part], { whole_years: 0, median_annual_return: null, worst_annual_return: null, worst_mark_max_drawdown: null, passes: null }, {}, { judged_on: "holdout", missing: [] });
  assert.equal(hl.unjudged(r, "veto").word, "no whole veto year");
  assert.equal(hl.partReading(r, "veto").why, "no whole veto year");
  r.summary.missing = ["veto 2021"];
  assert.equal(hl.unjudged(r, "veto").word, "not replayed yet", "a whole year is planned and has no run yet");
});

test("the line opened first is the one whose leading participant is read on the most parts, else the first line", () => {
  const unread = { ...line([{ ...row(1, []), summary: null }]), line: "unread" };
  const vetoOnly = { ...line([row(2, [], {}, { annual_return: null, mark_max_drawdown: null })]), line: "veto only" };
  const vetoOnlyPasses = { ...line([row(5, [], { passes: true }, { annual_return: null, passes: null, deflated_sharpe_with_prior_trials: null }, { passes: null, missing: ["holdout"] })]), line: "veto only, passing" };
  const both = { ...line([row(3, [])]), line: "both" };
  assert.equal(hl.openingLine([unread, vetoOnly, both], (l) => hl.leading(l)).line, "both");
  assert.equal(hl.openingLine([unread, vetoOnly, vetoOnlyPasses], (l) => hl.leading(l)).line, "veto only, passing", "on equal parts read: nothing failing first");
  assert.equal(hl.openingLine([unread], (l) => hl.leading(l)).line, "unread", "none read: the first line");
  assert.equal(hl.openingLine([], (l) => hl.leading(l)), null);
});

test("the leading one's line of returns keeps one point per segment slot: a missing or short segment is a gap, never a shift", () => {
  const cols = [{ id: "veto-none-0", kind: "veto", label: "", sub: "", none: true }, { id: "veto-2019-10", kind: "veto", label: "2019-10", sub: "" },
    { id: "veto-2020-10", kind: "veto", label: "2020-10", sub: "" }, { id: "development", kind: "development", label: "Development", sub: "" },
    { id: "holdout", kind: "holdout", label: "Holdout", sub: "" }, { id: "holdout-1", kind: "holdout_year", label: "Year 1", sub: "", index: 0 }];
  const r = row(1, [cell("veto", "2020-10", 0.3), cell("holdout", "holdout", 9.5, 0.1, { short: true })]);
  assert.deepEqual(hl.segmentReturns(r, cols), [null, null, 0.3, 0.1, null], "no run in 2019-10, a short holdout stub left out, the holdout's years not plotted");
});

test("a line's answer: passing rows counted, else none yet while some wait, else none passes", () => {
  const passes = row(1, [], { passes: true }, { passes: true }, { passes: true });
  const waits = row(2, [], {}, {}, { passes: null });
  assert.deepEqual(hl.lineAnswer(line([passes, row(3, [])])), { text: "1 of 2 pass", tone: "meets" });
  assert.deepEqual(hl.lineAnswer(line([waits, row(3, [])])), { text: "None passes yet", tone: "misses" });
  assert.deepEqual(hl.lineAnswer(line([row(3, [])])), { text: "No participant passes", tone: "misses" });
});

test("segments not run since the holdout failed are said so, never as passed, missing or unplanned", () => {
  const r = { ...row(1, [cell("holdout", "holdout")], { whole_years: 0, profitable_years: 0, losing_years: 0, median_annual_return: null, worst_annual_return: null,
    worst_mark_max_drawdown: null, worst_day_return: null, passes: null }, {}, { judged_on: "holdout" }), control_reproduces: null, not_run: ["2020-10", "development", "forward"] };
  assert.equal(h.vetoNotRun(r), true);
  assert.deepEqual(["2020-10", "2021-10", "development", "forward"].map((l) => h.notRun(r, l)), [true, false, true, true]);
  assert.equal(hl.unjudged(r, "veto").word, "not run · holdout failed", "not 'no whole veto year'");
  assert.equal(h.combinedTip(r.summary, true), "Fails the closing rule on the holdout; the other segments were not run once the holdout failed");
  assert.equal(hr.verdictOf(r), false);
  assert.equal(h.cause(r), "other", "no gain claimed for veto years not run");
  assert.equal(h.vetoNotRun({ ...r, not_run: ["development on the run's own image", "forward"] }), false, "neither is a veto year");
  assert.equal(h.vetoNotRun(row(2, [])), false, "an older server names none");
});

test("a closing summary's Markdown: no title, headings, nested and numbered items, bold and code", async () => {
  const md = await namespace("model/markdown.ts", { sources: [], packages: [] });
  const blocks = md.markdownBlocks("# Title\n\n## Scope\n- **Direction (`a**b`):** US open\n  - nested\n1. First\n   goes on\n\nPlain * text");
  assert.deepEqual(blocks, [{ kind: "heading", text: "Scope" }, { kind: "item", text: "**Direction (`a**b`):** US open", mark: "•", depth: 0 },
    { kind: "item", text: "nested", mark: "•", depth: 1 }, { kind: "item", text: "First\ngoes on", mark: "1.", depth: 0 }, { kind: "paragraph", text: "Plain * text" }]);
  assert.deepEqual(md.inlines(blocks[1].text), [{ kind: "bold", text: "Direction (`a**b`):" }, { kind: "text", text: " US open" }]);
  assert.deepEqual(md.inlines("2 * 3 * 4 in *Review*, a"), [{ kind: "text", text: "2 * 3 * 4 in " }, { kind: "italic", text: "Review" }, { kind: "text", text: ", a" }]);
  assert.deepEqual(md.inlines("2 ** n, then 3 ** n"), [{ kind: "text", text: "2 ** n, then 3 ** n" }], "an operator is no bold");
  assert.deepEqual(md.inlines("***Strong***"), [{ kind: "bold", text: "*Strong*" }], "bold around italic");
  assert.deepEqual(md.markdownBlocks("# Nothing passed"), [{ kind: "heading", text: "Nothing passed" }], "a title that is all there is stays");
  assert.deepEqual(md.markdownBlocks("One plain sentence."), [{ kind: "paragraph", text: "One plain sentence." }]);
});
