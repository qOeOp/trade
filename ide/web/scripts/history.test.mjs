// The History page's model (model/history.ts, historyReading.ts, historyLine.ts): each line's own columns, cells by
// column, the colour steps, the hidden rows, the orders, the verdict groups and the closest participant, the common
// name prefix and the target meters.
import assert from "node:assert/strict";
import { test } from "node:test";
import { namespace } from "./load.mjs";

const h = await namespace("model/history.ts", { sources: ["model/heat", "model/historyReading", "lib/format", "lib/time"], packages: [] });
const hr = await namespace("model/historyReading.ts", { sources: ["lib/format", "lib/time"], packages: [] });
const hl = await namespace("model/historyLine.ts", { sources: ["model/history", "model/heat", "model/historyReading", "lib/format", "lib/time"], packages: [] });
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
  assert.deepEqual(hl.widths(cols), [144, 120, 104, 116, 176, 104, 80, 76, 76, 76, 76, 76], "every segment slot one width");
  assert.deepEqual(hl.widths(cols, true).slice(0, 8), [144, 112, 96, 108, 168, 96, 76, 72], "a narrow pane narrows the reading columns and the verdict, not the names or the slots");
  assert.deepEqual(hl.widths(cols, false, 920 + 400).slice(8), [100, 100, 100, 100], "the slots share the width left over equally");
  assert.deepEqual(hl.widths(cols, false, 3000), [144, 120, 136, 148, 208, 136, 112, 108, 168, 168, 168, 168], "capped: the reading columns take a little more, then the table stops short");
  assert.deepEqual(hl.widths(cols, false, 900).slice(8), [76, 76, 76, 76], "a pane narrower than the columns: each slot at its least, the table scrolls");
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

test("a reading holds at or above its return target and at or below its drawdown target; each part's readings stand alone", () => {
  assert.equal(hl.holds(0.2, 0.2, "return"), true);
  assert.equal(hl.holds(0.1, 0.2, "return"), false);
  assert.equal(hl.holds(0.15, 0.15, "DD"), true);
  assert.equal(hl.holds(0.225, 0.15, "DD"), false);
  assert.equal(hl.pctTo(-0.0971, 1), "\u22129.7%");
  assert.equal(hl.points(0.036), "+3.6");
  const t = { max_drawdown: 0.15, annual_return: 0.2 };
  // cs-ctrend-ranker's mom4w@2: a veto drawdown of 26.5% with no median return read showed no drawdown at all
  const v = hl.partValues(row(1, [], { median_annual_return: null, worst_mark_max_drawdown: 0.265 }), t, "veto");
  assert.equal(v.ret, null, "the return not read");
  assert.equal(v.dd.value, 0.265); assert.equal(v.dd.ok, false); assert.ok(Math.abs(v.dd.gap - 0.115) < 1e-9, "the drawdown read without the return");
  const shortYears = row(1, [cell("veto", "2019-10", 0.1, 0.265, { whole_year: true, short: true })], { median_annual_return: null, worst_mark_max_drawdown: 0.265, meets_targets: false });
  assert.deepEqual(hl.partReading(shortYears, t, "veto").unread, [{ measure: "return", why: "short year" }], "a part that misses names why its return is not read: not \"not replayed yet\"");
  const h = hl.partValues(row(1, [], {}, { annual_return: 0.21, mark_max_drawdown: 0.19 }), t, "holdout");
  assert.deepEqual([h.ret.ok, h.dd.ok], [true, false]);
  assert.deepEqual(hl.partValues(row(1, [], {}, { annual_return: 0.21 }), null, "holdout").ret, { value: 0.21, ok: null, gap: null }, "no targets: read, not judged");
  assert.deepEqual(hl.partValues({ ...row(1, []), summary: null }, t, "veto"), { ret: null, dd: null });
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

test("a cell's colour follows the measure shown", () => {
  const m = cell("veto", "2020", 0.5, 0.35).measures;
  assert.equal(h.metricStep("annual_return", m), 3, "a 50% year is the brightest up");
  assert.equal(h.metricStep("mark_max_drawdown", m), -3, "the same year's 35% drawdown is the deepest down, not its return's colour");
  assert.deepEqual([0.02, 0.1, 0.2, 0.3].map((dd) => h.metricStep("mark_max_drawdown", { ...m, mark_max_drawdown: dd })), [0, -1, -2, -3]);
  assert.deepEqual([-2.5, 0.1, 1.2, null].map((s) => h.metricStep("sharpe_365", { ...m, sharpe_365: s })), [-3, 0, 2, null]);
  assert.match(h.colourWords("mark_max_drawdown"), /^max drawdown/);
});

test("an invalid cell names its cause; a decided miss says where it falls short; rows sort closest to the targets first", () => {
  const causes = [undefined, [], ["UNPROTECTED_POSITION"], ["FILL_ABOVE_BAR_VOLUME", "UNPROTECTED_POSITION"], ["NEW_CODE"], ["INTEGRITY_REPORTED_FAILED", "RUNNER_INTEGRITY_FAILED"]];
  assert.deepEqual(causes.map(hr.causeWord), ["Invalid", "Invalid", "No stop", "Fill > volume + No stop", "NEW_CODE", "Integrity"]);
  assert.deepEqual(causes.map(hr.tileCause), ["", "", "No stop", "both", "NEW_CODE", "Integrity"], "a tile's word is narrow");
  assert.equal(hr.tileCause(["FILL_ABOVE_BAR_VOLUME"]), "Fill>volume");
  const targets = { max_drawdown: 0.15, annual_return: 0.2 };
  const ddOnly = row(1, [], { meets_targets: true }, { annual_return: 0.21, mark_max_drawdown: 0.19, meets_targets: false });
  const both = row(2, [], { meets_targets: false, median_annual_return: 0.05, worst_mark_max_drawdown: 0.1 }, { annual_return: 0.14, mark_max_drawdown: 0.19, meets_targets: false });
  const words = (r) => hr.shortfalls(r, targets).map(hr.shortfallWords);
  assert.deepEqual(words(ddOnly), ["Holdout DD 19.00% > 15.00%"]);
  assert.deepEqual(words(both), ["Veto return 5.00% < 20.00%", "Holdout return 14.00% < 20.00%", "Holdout DD 19.00% > 15.00%"]);
  const [f] = hr.shortfalls(ddOnly, targets);
  assert.deepEqual([f.part, f.measure, +f.gap.toFixed(4)], ["holdout", "DD", 0.04]);
  assert.deepEqual(words({ ...ddOnly, summary: { ...ddOnly.summary, meets_targets: null } }), ["Holdout DD 19.00% > 15.00%"], "a part judged short shows while the verdict waits");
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
  assert.deepEqual(hl.lineColumns(a).map((c) => c.id), ["development", "holdout", "holdout-1", "holdout-2"]);
  assert.deepEqual(hl.lineColumns(line([row(2, [cell("holdout", "holdout")])])).map((c) => c.id), ["development", "holdout"], "no years, no year columns");
  assert.equal(hr.holdoutYear(a.rows[0], 1).annual_return, -0.05);
  assert.equal(hr.holdoutYear(a.rows[1], 0), null);
  assert.deepEqual(hr.verdictCounts(a), { meets: 1, misses: 1, undecided: 1 });
});

test("the closest order groups by verdict first, so a row with an invalid holdout never passes one judged on both in the table", () => {
  const targets = { max_drawdown: 0.15, annual_return: 0.2 };
  // Undecided: only the veto years read (the holdout invalid), 0.097 short of the return.
  const halfRead = row(1, [cell("holdout", "holdout", 0, 0, { status: "invalid", measures: undefined, causes: ["UNPROTECTED_POSITION"] })],
    { median_annual_return: 0.103, worst_mark_max_drawdown: 0.12 }, { annual_return: null, mark_max_drawdown: null, meets_targets: null },
    { meets_targets: null, judged_on: null, missing: ["control", "holdout"] });
  // Misses: both read, 0.147 short on the veto return and 0.037 over on the holdout drawdown.
  const bothRead = row(2, [], { median_annual_return: 0.053, worst_mark_max_drawdown: 0.13 }, { annual_return: 0.2, mark_max_drawdown: 0.187 });
  const meets = row(3, [], { meets_targets: true }, { meets_targets: true }, { meets_targets: true });
  const voided = { ...row(4, []), summary: null };
  assert.ok(hr.gap(halfRead, targets) < hr.gap(bothRead, targets), "the defect's premise: the half-read row's gap is smaller");
  assert.deepEqual(h.ordered([voided, halfRead, bothRead, meets], "closest", targets).map((r) => r.run), [3, 2, 1, 4]);
  const l = { ...line([voided, halfRead, bothRead]), targets };
  assert.equal(hl.closest(l).run, 2, "the closest pick: a row judged on both parts beats one already short with fewer read");
  assert.equal(hl.closest({ ...l, rows: [voided, halfRead] }).run, 1);
  assert.equal(hl.closest({ ...l, targets: null }), null, "no targets, no closest");
  assert.equal(hl.closest({ ...l, rows: [voided] }), null);
});

test("rows order by verdict (meets, misses, undecided), keeping their order within each", () => {
  const miss = row(1, []), meets = row(2, [], {}, {}, { meets_targets: true });
  const waits = row(3, [], {}, {}, { meets_targets: null, missing: ["control", "holdout"] }), waits2 = row(4, [], {}, {}, { meets_targets: null, missing: ["control"] });
  const waits3 = row(5, [], {}, {}, { meets_targets: null, missing: ["veto 2019-10", "control", "holdout"] }), voided = { ...row(6, []), summary: null };
  const gs = hl.groups([waits, miss, meets, waits2, waits3, voided]);
  assert.deepEqual(gs.map((g) => [g.verdict, g.rows.map((r) => r.run)]), [[true, [2]], [false, [1]], [null, [3, 4, 5, 6]]]);
  assert.deepEqual(hl.groups([miss]).map((g) => g.verdict), [false], "a group without rows is left out");
  assert.deepEqual([miss, meets, waits3, voided].map(hl.verdictNote), ["veto, holdout", "veto + holdout", "veto, control, holdout", "control replay differs"]);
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
  const targets = { max_drawdown: 0.15, annual_return: 0.2 };
  const r = row(7, [], { median_annual_return: 0.25, worst_mark_max_drawdown: 0.186 }, { annual_return: null, mark_max_drawdown: null, meets_targets: null });
  assert.deepEqual(hl.partReading(r, targets, "veto").short.map((f) => [f.measure, +f.gap.toFixed(3)]), [["DD", 0.036]]);
  assert.equal(hl.partReading(r, targets, "holdout").why, "not replayed yet");
  assert.equal(hl.partReading(row(8, [], { meets_targets: true }), targets, "veto").holds, true);
  const shortYear = row(9, [cell("veto", "2020-10", 0.1, 0.03, { short: true })], { meets_targets: true, median_annual_return: null, worst_mark_max_drawdown: 0.03 });
  assert.deepEqual(hl.partReading(shortYear, targets, "veto").unread, [{ measure: "return", why: "short year" }], "a short whole year: its drawdown alone holds");
  assert.deepEqual(hl.partReading(row(10, [], { meets_targets: true }), targets, "veto").unread, [], "both read");
});

test("within one verdict the gap orders; only at an equal gap does a row read on both parts come first", () => {
  const targets = { max_drawdown: 0.25, annual_return: 0.5 };
  // Each 0.25 short of the targets (exact in binary): the veto years alone, or 0.125 on each part.
  const vetoOnly = row(1, [], { median_annual_return: 0.25, worst_mark_max_drawdown: 0.125 }, { annual_return: null, mark_max_drawdown: null, meets_targets: null });
  const both = row(2, [], { median_annual_return: 0.375, worst_mark_max_drawdown: 0.125 }, { annual_return: 0.375, mark_max_drawdown: 0.125 });
  assert.deepEqual(h.ordered([vetoOnly, both], "closest", targets).map((r) => r.run), [2, 1], "equal gaps: read on both first");
  const nearer = row(3, [], { median_annual_return: 0.4375, worst_mark_max_drawdown: 0.125 }, { annual_return: null, mark_max_drawdown: null, meets_targets: null });
  assert.deepEqual(h.ordered([both, nearer], "closest", targets).map((r) => r.run), [3, 2], "a smaller gap leads whatever it reads");
  const l = { ...line([nearer, both]), targets };
  assert.equal(hl.closest(l, [both]).run, 2, "the closest is picked from the rows the table lists");
});

test("the rows the filters hide are counted for the line, whole groups included", () => {
  assert.equal(hl.hiddenWords({ meets: 0, misses: 2, undecided: 0 }), "2 rows hidden by the filters: 2 misses");
  assert.equal(hl.hiddenWords({ meets: 0, misses: 1, undecided: 3 }), "4 rows hidden by the filters: 1 miss · 3 undecided");
  assert.equal(hl.hiddenWords({ meets: 0, misses: 0, undecided: 0 }), "");
  const edgeless = row(1, [], { median_annual_return: -0.1 }, { annual_return: -0.1 }), kept = row(2, [], {}, {}, { meets_targets: null, missing: ["control"] });
  const l = line([edgeless, kept]), listed = l.rows.filter((r) => !h.noEdge(r));
  assert.deepEqual(hl.groups(listed).map((g) => g.verdict), [null], "the misses group is gone with its only row");
  assert.deepEqual(hr.verdictCounts({ ...l, rows: l.rows.filter(h.noEdge) }), { meets: 0, misses: 1, undecided: 0 }, "still counted for the line");
});

test("closest: a meeting row, then an undecided one with nothing short, then the rows read on most parts by gap", () => {
  const targets = { max_drawdown: 0.25, annual_return: 0.5 };
  const miss = row(1, [], { median_annual_return: 0.4375, worst_mark_max_drawdown: 0.125 }, { annual_return: 0.5, mark_max_drawdown: 0.125, meets_targets: true });
  const open = row(2, [], { median_annual_return: 0.5, worst_mark_max_drawdown: 0.125, meets_targets: true }, { annual_return: null, mark_max_drawdown: null, meets_targets: null },
    { meets_targets: null, missing: ["holdout"] });
  const shortWaiting = row(3, [], { median_annual_return: 0.25, worst_mark_max_drawdown: 0.125 }, { annual_return: null, mark_max_drawdown: null, meets_targets: null },
    { meets_targets: null, missing: ["control", "holdout"] });
  const l = { ...line([shortWaiting, miss, open]), targets };
  assert.equal(hl.closest(l).run, 2, "nothing short yet: it may still meet, so it is closer than any miss");
  assert.equal(hl.closest(l, [shortWaiting, miss]).run, 1, "a row read on both parts comes before one already short with fewer read");
  assert.equal(hl.closest({ ...l, rows: [...l.rows, row(4, [], {}, {}, { meets_targets: true })] }).run, 4);
  assert.deepEqual(hl.groups(h.ordered(l.rows, "closest", targets)).map((g) => g.verdict), [false, null], "the table keeps Misses before Undecided");
});

test("a row with no whole veto year: not judged for that, and judged on the holdout alone", () => {
  const part = cell("veto", "2021-01", 0.1, 0.1, { whole_year: false });
  const r = row(1, [part], { whole_years: 0, median_annual_return: null, worst_mark_max_drawdown: null, meets_targets: null }, {}, { judged_on: "holdout", missing: [] });
  assert.equal(hl.unjudged(r, "veto").word, "no whole veto year");
  assert.equal(hl.partReading(r, { max_drawdown: 0.15, annual_return: 0.2 }, "veto").why, "no whole veto year");
  assert.equal(hl.pctTarget(0.125), "12.5%");
  assert.equal(hl.pctTarget(0.2), "20%");
  assert.equal(hl.points(-0.0004), "0.0");
});

test("the line opened first is the one whose closest participant is read on the most parts, else the first line", () => {
  const unread = { ...line([{ ...row(1, []), summary: null }]), line: "unread" };
  const vetoOnly = { ...line([row(2, [], {}, { annual_return: null, mark_max_drawdown: null })]), line: "veto only" };
  const both = { ...line([row(3, [])]), line: "both" };
  assert.equal(hl.openingLine([unread, vetoOnly, both], (l) => hl.closest(l)).line, "both");
  assert.equal(hl.openingLine([unread], (l) => hl.closest(l)).line, "unread", "none read: the first line");
  assert.equal(hl.openingLine([], (l) => hl.closest(l)), null);
});

test("the closest one's line of returns keeps one point per segment slot: a missing or short segment is a gap, never a shift", () => {
  const cols = [{ id: "veto-none-0", kind: "veto", label: "", sub: "", none: true }, { id: "veto-2019-10", kind: "veto", label: "2019-10", sub: "" },
    { id: "veto-2020-10", kind: "veto", label: "2020-10", sub: "" }, { id: "development", kind: "development", label: "Development", sub: "" },
    { id: "holdout", kind: "holdout", label: "Holdout", sub: "" }, { id: "holdout-1", kind: "holdout_year", label: "Year 1", sub: "", index: 0 }];
  const r = row(1, [cell("veto", "2020-10", 0.3), cell("holdout", "holdout", 9.5, 0.1, { short: true })]);
  assert.deepEqual(hl.segmentReturns(r, cols), [null, null, 0.3, 0.1, null], "no run in 2019-10, a short holdout stub left out, the holdout's years not plotted");
});

test("a line's answer: meeting rows counted, else none yet while some wait, else none meets; no targets said", () => {
  const meets = row(1, [], { meets_targets: true }, { meets_targets: true }, { meets_targets: true });
  const waits = row(2, [], {}, {}, { meets_targets: null });
  assert.deepEqual(hl.lineAnswer(line([meets, row(3, [])])), { text: "1 of 2 meet the targets", tone: "meets" });
  assert.deepEqual(hl.lineAnswer(line([waits, row(3, [])])), { text: "None meets yet", tone: "misses" });
  assert.deepEqual(hl.lineAnswer(line([row(3, [])])), { text: "No participant meets the targets", tone: "misses" });
  assert.deepEqual(hl.lineAnswer({ ...line([row(3, [])]), targets: null }), { text: "No targets set", tone: "none" });
});
