// One line of the History page as the page lays it out: its own segment columns (only those some row has), the
// participants' common name prefix, the rows grouped by verdict, the closest participant, the target meters' values,
// each column's invalid runs and what a part of the closest participant reads. Everything is read from
// `research history`; nothing here decides a verdict.
import { MISSING } from "../lib/format";
import type { HistoryCell, HistoryLine, HistoryRow } from "../lib/historyApi";
import { ordered, type Order } from "./history";
import { causeNames, shortfalls, verdictOf, type Part, type Shortfall } from "./historyReading";

/** A percent to `digits` places, with a true minus: 10.3%, −9.70%. */
export const pctTo = (v: number | null | undefined, digits: number): string =>
  v == null ? MISSING : `${(+(v * 100).toFixed(digits) || 0).toFixed(digits)}%`.replace(/^-/, "−");
/** A gap in percentage points, signed: +3.6, −9.7. */
export const points = (v: number): string => `${v > 0 ? "+" : "−"}${(Math.abs(v) * 100).toFixed(1)}`;

export type Column = { id: string; kind: "veto" | "development" | "holdout" | "holdout_year" | "forward"; label: string; sub: string; index?: number };
/** The table's fixed column widths, shared with the line's header so its bands start on the table's edges: the
 *  participant, the verdict, the veto meters, the years, the holdout meters, the DSR, then each segment tile (the
 *  first a little wider for the rule before it, the development period wider for its dates). */
const FIXED = [192, 128, 152, 104, 152, 104] as const;
export const widths = (cols: readonly Column[]): number[] =>
  [...FIXED, ...cols.map((c, i) => (i === 0 ? 88 : c.kind === "development" ? 96 : 84))];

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
    { id: "development", kind: "development", label: "Development", sub: `${month(line.dev_start)} → ${month(line.dev_end)}` },
    ...held ? [{ id: "holdout", kind: "holdout", label: "Holdout", sub: `${month(held.trade_start)} → ${month(held.trade_end)}` } as Column] : [],
    ...[0, 1].filter((i) => cells.some((c) => c.kind === "holdout" && c.years?.[i]))
      .map((i): Column => ({ id: `holdout-${i + 1}`, kind: "holdout_year", label: `Year ${i + 1}`, sub: "close DD", index: i })),
    ...cells.some((c) => c.kind === "forward") ? [{ id: "forward", kind: "forward", label: "Forward", sub: "to market end" } as Column] : [],
  ];
}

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

/** The line's closest participant: the first row of the closest order that has a summary; none without targets. */
export function closest(line: HistoryLine): HistoryRow | null {
  const t = line.targets;
  if (!t || t.annual_return == null || t.max_drawdown == null) return null;
  return ordered(line.rows, "closest" satisfies Order, t).find((r) => r.summary) ?? null;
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
  if (group.verdict === true) return "meet both targets on the veto years and the holdout";
  if (group.verdict === false) return "short of a target on the parts named under the word, the value in amber";
  const need = new Map<string, number>();
  for (const r of group.rows) { const k = r.summary ? needWords(r.summary.missing).join(", ") || "nothing named" : "control replay differs"; need.set(k, (need.get(k) ?? 0) + 1); }
  return `waiting on ${[...need].sort((a, b) => b[1] - a[1]).map(([k, n]) => `${k}: ${n}`).join(" · ")}`;
}

/** A column's invalid runs over the line's rows (a run with no contract to trade is not invalid), with their causes'
 *  words, most common first. */
export function invalidAt(line: HistoryLine, column: Column): { count: number; causes: [string, number][] } {
  const cells = line.rows.map((r) => cellAt(r, column)).filter((c): c is HistoryCell => !!c && c.status === "invalid" && !c.untradable);
  const by = new Map<string, number>();
  for (const c of cells) for (const w of causeNames(c.causes)) by.set(w, (by.get(w) ?? 0) + 1);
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
  if (part === "holdout" && runs.some((c) => c.cut)) return { word: "cut short", causes: [] };
  return { word: runs.length ? "not run yet" : "not replayed yet", causes: [] };
}

/** What one part of a row reads against the targets, for the line's header: its shortfalls, that it holds, or why it is
 *  not judged. */
export function partReading(row: HistoryRow, targets: HistoryLine["targets"], part: Part): { short: Shortfall[]; holds: boolean; why: string | null } {
  const short = shortfalls(row, targets).filter((f) => f.part === part), ok = row.summary?.[part].meets_targets ?? null;
  return { short, holds: ok === true, why: short.length || ok !== null ? null : unjudged(row, part).word };
}
