// One line of the History page as the page lays it out: its own segment columns (only those some row has), the
// participants' common name prefix, the rows grouped by verdict, the closest participant, the target meters' values,
// each column's invalid runs and what a part of the closest participant reads. Everything is read from
// `research history`; nothing here decides a verdict.
import { MISSING } from "../lib/format";
import type { HistoryCell, HistoryLine, HistoryRow } from "../lib/historyApi";
import { ordered, partsRead, type Order } from "./history";
import { causeNames, gap, shortfalls, verdictCounts, verdictOf, type Part, type Shortfall } from "./historyReading";

/** A percent to `digits` places, with a true minus: 10.3%, −9.70%. */
export const pctTo = (v: number | null | undefined, digits: number): string =>
  v == null ? MISSING : `${(+(v * 100).toFixed(digits) || 0).toFixed(digits)}%`.replace(/^-/, "−");
/** A target in percent, a decimal only when it has one: 20%, 12.5%. */
export const pctTarget = (v: number | null | undefined): string => pctTo(v, v != null && Math.abs(v * 100 - Math.round(v * 100)) > 1e-9 ? 1 : 0);
/** A gap in percentage points, signed: +3.6, −9.7; one that rounds to zero is 0.0. */
export const points = (v: number): string => (Math.abs(v) * 100 < 0.05 ? "0.0" : `${v > 0 ? "+" : "−"}${(Math.abs(v) * 100).toFixed(1)}`);

/** A segment column; `none`: a slot this line has no such segment in, kept so the page's lines share one set of slots. */
export type Column = { id: string; kind: "veto" | "development" | "holdout" | "holdout_year" | "forward"; label: string; sub: string; index?: number; none?: boolean };
/** The table's fixed column widths, shared with the line's head row so its cells start on the table's edges: the
 *  participant, the verdict, the veto years' return, drawdown and years, the holdout's return, drawdown and DSR, then
 *  each segment slot; in a `narrow` pane the fixed ones narrow. Given the width to `fill`, the slots share what is left
 *  equally, each at least SLOT_MIN and at most SLOT_MAX; past that the six reading columns take up to READING_MORE
 *  each, then the table stops short of the pane. */
const SLOT_MIN = 76, SLOT_MAX = 168, READING_MORE = 32;
const FIXED = [144, 120, 104, 116, 176, 104, 80, 76] as const, NARROW = [144, 112, 96, 108, 168, 96, 76, 72] as const;
export function widths(cols: readonly Column[], narrow = false, fill = 0): number[] {
  const fixed = narrow ? NARROW : FIXED, used = fixed.reduce((a, b) => a + b, 0), n = Math.max(1, cols.length);
  const slot = Math.floor(Math.max(SLOT_MIN, Math.min(SLOT_MAX, (fill - used) / n)));
  const more = Math.floor(Math.max(0, Math.min(READING_MORE, (fill - used - slot * n) / 6)));
  return [...fixed.map((w, i) => (i >= 2 ? w + more : w)), ...cols.map(() => slot)];
}

/** The head rows' tracks over a table of widths `w`: the line, its answer, the closest participant and its lowest return
 *  at widths of their own, its deepest drawdown ending where the table's first segment slot does, then over the other
 *  slots the line of the closest one's returns, never narrower than its chart, and the replays at the right end; a
 *  narrow pane drops the line of returns. With few slots the tracks run past the table rather than below their floors. */
const HEAD = [248, 176, 176, 192] as const, HEAD_NARROW = [248, 176, 160, 176] as const;
export const REPLAYED = 216, SPARK = 180;
export function headTracks(w: readonly number[], narrow: boolean): number[] {
  const sum = (xs: readonly number[]) => xs.reduce((a, b) => a + b, 0), head = narrow ? HEAD_NARROW : HEAD;
  const lead = sum(w.slice(0, 9)) - sum(head), tiles = sum(w.slice(9));
  return [...head, lead, ...(narrow ? [Math.max(REPLAYED, tiles)] : [Math.max(SPARK, tiles - REPLAYED), REPLAYED])];
}

/** The page's segment slots, which every line's table takes so that a segment sits at the same place on every line:
 *  as many veto slots as the line with the most veto years has, then the development period, and the holdout, its
 *  years and the forward part where any line has them. */
export type Slots = { veto: number; tail: readonly Column[] };
export function pageSlots(lines: readonly HistoryLine[]): Slots {
  const own = lines.map(lineColumns), tail: Column[] = [];
  for (const id of ["development", "holdout", "holdout-1", "holdout-2", "forward"]) {
    const c = own.flat().find((x) => x.id === id);
    if (c) tail.push({ ...c, sub: "" });
  }
  return { veto: Math.max(0, ...own.map((cs) => cs.filter((c) => c.kind === "veto").length)), tail };
}
/** A line's columns in the page's slots: its veto years right-aligned against its development period (the latest
 *  year next to it, empty slots before the earliest), then each later slot, empty where the line has no such segment. */
export function slotted(line: HistoryLine, slots: Slots): Column[] {
  const own = lineColumns(line), vetos = own.filter((c) => c.kind === "veto");
  const pad = Array.from({ length: Math.max(0, slots.veto - vetos.length) }, (_, i): Column => ({ id: `veto-none-${i}`, kind: "veto", label: "", sub: "", none: true }));
  return [...pad, ...vetos, ...slots.tail.map((t) => own.find((c) => c.id === t.id) ?? { ...t, none: true })];
}

const month = (iso: string) => iso.slice(0, 7);

/** The line's own segment columns: each veto year some row has (oldest first, "from YYYY-MM" when part of a year),
 *  the development period, the holdout when some row has one, its years when some row has them, and the forward part
 *  only when some row has one. */
export function lineColumns(line: HistoryLine): Column[] {
  const cells = line.rows.flatMap((r) => r.cells), vetos = cells.filter((c) => c.kind === "veto");
  const years = [...new Set(vetos.map((c) => c.label))].sort();
  const held = cells.find((c) => c.kind === "holdout");
  return [
    ...years.map((y): Column => {
      const c = vetos.find((v) => v.label === y)!;
      return { id: `veto-${y}`, kind: "veto", label: y, sub: c.whole_year ? "whole year" : `from ${month(c.trade_start)}` };
    }),
    { id: "development", kind: "development", label: "Development", sub: `to ${month(line.dev_end)}` },
    ...held ? [{ id: "holdout", kind: "holdout", label: "Holdout", sub: `to ${month(held.trade_end)}` } as Column] : [],
    ...[0, 1].filter((i) => cells.some((c) => c.kind === "holdout" && c.years?.[i]))
      .map((i): Column => ({ id: `holdout-${i + 1}`, kind: "holdout_year", label: `Year ${i + 1}`, sub: "close DD", index: i })),
    ...cells.some((c) => c.kind === "forward") ? [{ id: "forward", kind: "forward", label: "Forward", sub: "to end" } as Column] : [],
  ];
}

/** A line's answer in words, whether any participant meets the targets, and its tone. */
export function lineAnswer(line: HistoryLine): { text: string; tone: "meets" | "misses" | "none" } {
  const c = verdictCounts(line);
  if (!line.targets) return { text: "No targets set", tone: "none" };
  if (c.meets) return { text: `${c.meets} of ${line.rows.length} meet the targets`, tone: "meets" };
  return { text: c.undecided ? "None meets yet" : "No participant meets the targets", tone: "misses" };
}

/** A row's annual return in each segment slot, oldest first (the holdout's years left out), for the head row's line of
 *  the closest participant: one value per slot, so a point stays over its segment; null for an empty slot, a segment
 *  without a reading and one too short to count (its annualised stub would flatten the rest). */
export const segmentReturns = (row: HistoryRow, cols: readonly Column[]): (number | null)[] =>
  cols.filter((c) => c.kind !== "holdout_year").map((c) => {
    const cell = c.none ? null : cellAt(row, c);
    return cell && !cell.short ? cell.measures?.annual_return ?? null : null;
  });

/** A row's run in a segment column (a holdout year has none of its own: historyReading's holdoutYear). */
export function cellAt(row: HistoryRow, column: Column): HistoryCell | null {
  if (column.kind === "development") return row.development;
  if (column.kind === "holdout_year") return null;
  if (column.kind === "veto") return row.cells.find((c) => c.kind === "veto" && c.label === column.label) ?? null;
  return row.cells.find((c) => c.kind === column.kind) ?? null;
}

/** The participants' common name prefix up to its last underscore ("cs_funding_carry_"), shown once in the table's
 *  corner; empty when the names share none, so a name is never stripped to nothing. */
export function commonPrefix(names: readonly (string | null)[]): string {
  const known = names.filter((n): n is string => !!n);
  let p = known[0] ?? "";
  for (const n of known) while (!n.startsWith(p)) p = p.slice(0, -1);
  return p.includes("_") ? p.slice(0, p.lastIndexOf("_") + 1) : "";
}
/** A row's name without the line's prefix. */
export const shortName = (row: HistoryRow, prefix: string): string => {
  const name = row.candidate ?? row.source_sha256.slice(0, 12);
  return prefix && name.startsWith(prefix) ? name.slice(prefix.length) : name;
};

export type Group = { verdict: boolean | null; rows: HistoryRow[] };
/** The rows, already in their order, split by verdict: meeting, missing, undecided; a group without rows is left out. */
export const groups = (rows: readonly HistoryRow[]): Group[] =>
  ([true, false, null] as const).map((verdict) => ({ verdict, rows: rows.filter((r) => verdictOf(r) === verdict) })).filter((g) => g.rows.length);

/** The line's closest participant among the rows the table lists (`rows`, after the page's filters; all of them by
 *  default), of those with a summary: a meeting row, else an undecided one with nothing short yet (it may still meet),
 *  else the least gap, ties kept in the closest order; none without targets. */
export function closest(line: HistoryLine, rows: readonly HistoryRow[] = line.rows): HistoryRow | null {
  const t = line.targets;
  if (!t || t.annual_return == null || t.max_drawdown == null) return null;
  const rank = (r: HistoryRow) => (verdictOf(r) === true ? 0 : verdictOf(r) === null && partsRead(r) > 0 && !shortfalls(r, t).length ? 1 : 2);
  const listed = ordered(rows, "closest" satisfies Order, t).filter((r) => r.summary);
  const far = (r: HistoryRow) => gap(r, t) ?? Infinity;
  return listed.map((r, i) => [r, i] as const).sort(([a, i], [b, j]) => rank(a) - rank(b) || (rank(a) === 2 ? partsRead(b) - partsRead(a) || far(a) - far(b) : 0) || i - j)[0]?.[0] ?? null;
}

/** The line to open first: the one whose closest participant (`near`, by line) is read on the most parts, then
 *  meets, may still meet or misses, then has the least gap to its line's targets; the first line when none has one. */
export function openingLine(lines: readonly HistoryLine[], near: (line: HistoryLine) => HistoryRow | null): HistoryLine | null {
  const rank = (r: HistoryRow, l: HistoryLine) => (verdictOf(r) === true ? 0 : verdictOf(r) === null && !shortfalls(r, l.targets).length ? 1 : 2);
  const found = lines.map((l) => [l, near(l)] as const).filter((x): x is readonly [HistoryLine, HistoryRow] => x[1] !== null && partsRead(x[1]) > 0);
  found.sort(([la, a], [lb, b]) => partsRead(b) - partsRead(a) || rank(a, la) - rank(b, lb) || (gap(a, la.targets) ?? Infinity) - (gap(b, lb.targets) ?? Infinity));
  return found[0]?.[0] ?? lines[0] ?? null;
}

/** The rows the filters hide, by verdict, in words ("3 rows hidden by the filters: 2 misses · 1 undecided"), or "". */
export function hiddenWords(n: { meets: number; misses: number; undecided: number }): string {
  const total = n.meets + n.misses + n.undecided, parts = [n.meets && `${n.meets} meet`, n.misses && `${n.misses} ${n.misses === 1 ? "miss" : "misses"}`, n.undecided && `${n.undecided} undecided`].filter(Boolean);
  return total ? `${total} ${total === 1 ? "row" : "rows"} hidden by the filters: ${parts.join(" · ")}` : "";
}

/** A target meter's reading: the fill as a share of a track whose middle is the target, and whether it holds (a return
 *  at least the target, a drawdown at most it). */
export function meter(value: number, target: number, kind: "return" | "DD"): { fill: number; ok: boolean } {
  return { fill: target > 0 ? Math.max(0, Math.min(1, value / (2 * target))) : 0, ok: kind === "return" ? value >= target : value <= target };
}

/** The closest reading of a row: its lowest return and its deepest drawdown over the parts read, each with the part. */
export function binding(row: HistoryRow): { ret: { part: Part; value: number } | null; dd: { part: Part; value: number } | null } {
  const s = row.summary;
  const parts = !s ? [] : ([["veto", s.veto.median_annual_return, s.veto.worst_mark_max_drawdown], ["holdout", s.holdout.annual_return, s.holdout.mark_max_drawdown]] as const)
    .filter((p): p is readonly [Part, number, number] => p[1] != null && p[2] != null);
  const lo = parts.reduce<typeof parts[number] | null>((m, p) => (!m || p[1] < m[1] ? p : m), null);
  const hi = parts.reduce<typeof parts[number] | null>((m, p) => (!m || p[2] > m[2] ? p : m), null);
  return { ret: lo && { part: lo[0], value: lo[1] }, dd: hi && { part: hi[0], value: hi[2] } };
}

/** A summary's `missing` as short words: a veto year by its label, the control run as "control replay". */
export const needWords = (missing: readonly string[] | undefined): string[] =>
  (missing ?? []).map((m) => m.startsWith("veto ") ? m.slice(5) : m === "control" ? "control replay" : m);

/** The small line under a verdict: the parts it read (meets), the parts short (misses) or what it waits on. */
export function verdictNote(row: HistoryRow): string {
  const s = row.summary;
  if (!s) return "control replay differs";
  if (s.meets_targets === true) return s.judged_on === "holdout" ? "holdout" : "veto + holdout";
  if (s.meets_targets === false) return (["veto", "holdout"] as const).filter((p) => s[p].meets_targets === false).join(", ");
  return [...new Set((s.missing ?? []).map((m) => m.startsWith("veto ") ? "veto" : m))].join(", ");
}

/** Why a group's rows are where they are, one line: for the undecided, what they wait on, counted. */
export function groupNote(group: Group): string {
  const alone = group.rows.filter((r) => r.summary?.judged_on === "holdout").length, all = alone === group.rows.length;
  const aside = alone && !all ? ` · ${alone} on the holdout alone (no whole veto year)` : "";
  if (group.verdict === true) return `meet both targets ${all ? "on the holdout alone (no whole veto year)" : "on the veto years and the holdout"}${aside}`;
  if (group.verdict === false) return `short of a target on the parts named under the word, the value in amber${all ? " · on the holdout alone (no whole veto year)" : aside}`;
  const need = new Map<string, number>();
  for (const r of group.rows) { const k = r.summary ? needWords(r.summary.missing).join(", ") || "nothing named" : "control replay differs"; need.set(k, (need.get(k) ?? 0) + 1); }
  return `waiting on ${[...need].sort((a, b) => b[1] - a[1]).map(([k, n]) => `${k}: ${n}`).join(" · ")}`;
}

/** A column's invalid runs over the line's rows, as the line's replay count counts them, with their causes' words,
 *  most common first; a run with no contract to trade yet reads "No warm-up", as its tile does. */
export function invalidAt(line: HistoryLine, column: Column): { count: number; causes: [string, number][] } {
  const cells = line.rows.map((r) => cellAt(r, column)).filter((c): c is HistoryCell => !!c && c.status === "invalid");
  const by = new Map<string, number>();
  for (const c of cells) for (const w of c.untradable ? ["No warm-up"] : causeNames(c.causes)) by.set(w, (by.get(w) ?? 0) + 1);
  return { count: cells.length, causes: [...by].sort((a, b) => b[1] - a[1]) };
}

/** Why a part of a row is not judged, in words: an invalid run (with its causes), one not run yet, or none. */
export function unjudged(row: HistoryRow, part: Part): { word: string; causes: string[] } {
  const s = row.summary;
  if (!s) return { word: "no verdict", causes: [] };
  const runs = part === "holdout" ? row.cells.filter((c) => c.kind === "holdout")
    : row.cells.filter((c) => c.kind === "veto" && (s.missing ?? []).includes(`veto ${c.label}`));
  const bad = runs.filter((c) => c.status === "invalid" && !c.untradable);
  if (bad.length) return { word: "invalid", causes: [...new Set(bad.flatMap((c) => causeNames(c.causes)))] };
  // Every veto segment ran but none is a whole year (report/history.py's _veto): nothing to judge them on.
  if (part === "veto" && s.veto.whole_years === 0) return { word: "no whole veto year", causes: [] };
  if (part === "holdout" && runs.some((c) => c.cut)) return { word: "cut short", causes: [] };
  return { word: runs.length ? "not run yet" : "not replayed yet", causes: [] };
}

/** What one part of a row reads against the targets, for the line's header: its shortfalls, that it holds, or why it is
 *  not judged. A part that holds on one reading alone names the other in `unread`, with why when the page can tell:
 *  the veto years' return is not read when every whole year is under the short-segment days (its drawdown alone counts). */
export function partReading(row: HistoryRow, targets: HistoryLine["targets"], part: Part): {
  short: Shortfall[]; holds: boolean; why: string | null; unread: { measure: "return" | "DD"; why: string | null }[];
} {
  const s = row.summary, short = shortfalls(row, targets).filter((f) => f.part === part), ok = s?.[part].meets_targets ?? null;
  const [ret, dd] = !s ? [null, null] : part === "veto" ? [s.veto.median_annual_return, s.veto.worst_mark_max_drawdown] : [s.holdout.annual_return, s.holdout.mark_max_drawdown];
  const whole = row.cells.filter((c) => c.kind === (part === "veto" ? "veto" : "holdout") && (part !== "veto" || c.whole_year) && c.measures);
  const shortYear = whole.length > 0 && whole.every((c) => c.short) ? (part === "veto" ? "short year" : "short holdout") : null;
  const unread = ok !== true ? [] : ([["return", ret], ["DD", dd]] as const).filter(([, v]) => v == null).map(([measure]) => ({ measure, why: shortYear }));
  return { short, holds: ok === true, why: short.length || ok !== null ? null : unjudged(row, part).word, unread };
}
