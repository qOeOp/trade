// One line of the History page as the page lays it out: its own segment columns (only those some row has), the
// participants' common name prefix, the rows grouped by verdict, the leading participant, its gates and readings,
// each column's invalid runs and what a part of the leading participant reads. Everything is read from
// `research history`; nothing here decides a verdict.
import { MISSING } from "../lib/format";
import type { HistoryCell, HistoryLine, HistoryRow } from "../lib/historyApi";
import { holdoutDsr, ordered, partsRead, vetoNotRun } from "./history";
import { causeNames, failures, verdictCounts, verdictOf, type Failure, type Part } from "./historyReading";

/** A percent to `digits` places, with a true minus: 10.3%, −9.70%. */
export const pctTo = (v: number | null | undefined, digits: number): string =>
  v == null ? MISSING : `${(+(v * 100).toFixed(digits) || 0).toFixed(digits)}%`.replace(/^-/, "−");

/** A segment column; `none`: a slot this line has no such segment in, kept so the page's lines share one set of slots. */
export type Column = { id: string; kind: "veto" | "development" | "holdout" | "holdout_year" | "forward"; label: string; sub: string; index?: number; none?: boolean };
/** The table's column widths. The first eight stay in place while the segments scroll, each as wide as its longest
 *  text, so nothing in them is cut: the participant and the verdict by the page's longest name and note (`texts`), then the
 *  veto years' worst year, drawdown and years, the holdout's DSR, return and drawdown. The segment slots share what the
 *  pane has left, each at least SLOT_MIN and at most SLOT_MAX; `pinned`: the pane leaves at least two slots beside the
 *  eight, else the whole table scrolls. */
const SLOT_MIN = 108, SLOT_MAX = 168, PAD = 20;
/** A character's width in the table's dense and small sizes (the page's face is monospaced), rounded up. */
const DENSE = 8, SMALL = 7.4;
const READINGS = [136, 136, 176, 84, 128, 92] as const;
export type Texts = { name: number; note: number };
export function widths(count: number, texts: Texts, fill = 0): { left: number[]; slot: number; pinned: boolean } {
  const left = [Math.max(112, Math.ceil(texts.name * DENSE) + PAD), Math.max(96, Math.ceil(texts.note * SMALL) + PAD), ...READINGS];
  const room = fill - left.reduce((a, b) => a + b, 0);
  return { left, slot: Math.floor(Math.max(SLOT_MIN, Math.min(SLOT_MAX, room / Math.max(1, count)))), pinned: room >= 2 * SLOT_MIN };
}
/** The longest participant name (without its line's prefix) and verdict note over the page's lines, in characters. */
export function pageTexts(lines: readonly HistoryLine[]): Texts {
  const longest = (words: string[]) => Math.max(0, ...words.map((w) => w.length));
  return { name: longest(lines.flatMap((l) => { const prefix = commonPrefix(l.rows.map((r) => r.candidate)); return l.rows.map((r) => shortName(r, prefix)); })),
           note: longest(lines.flatMap((l) => l.rows).filter((r) => r.summary?.passes !== null).map(verdictNote)) };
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

/** A line's answer in words, whether any participant passes the closing rule, and its tone. */
export function lineAnswer(line: HistoryLine): { text: string; tone: "meets" | "misses" } {
  const c = verdictCounts(line);
  if (c.passes) return { text: `${c.passes} of ${line.rows.length} pass`, tone: "meets" };
  return { text: c.undecided ? "None passes yet" : "No participant passes", tone: "misses" };
}

/** A row's annual return in each segment slot, oldest first (the holdout's years left out), for the head row's line of
 *  the leading participant: one value per slot, so a point stays over its segment; null for an empty slot, a segment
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
/** The rows, already in their order, split by verdict: passing, failing, undecided; a group without rows is left out. */
export const groups = (rows: readonly HistoryRow[]): Group[] =>
  ([true, false, null] as const).map((verdict) => ({ verdict, rows: rows.filter((r) => verdictOf(r) === verdict) })).filter((g) => g.rows.length);

/** The line's leading participant among the rows the table lists (`rows`, after the page's filters; all of them by
 *  default), of those with a summary: a passing row, else an undecided one with nothing failing yet (it may still
 *  pass), else the one read on most parts, ties kept in the verdict order (by the holdout's deflated Sharpe). */
export function leading(line: HistoryLine, rows: readonly HistoryRow[] = line.rows): HistoryRow | null {
  const rank = (r: HistoryRow) => (verdictOf(r) === true ? 0 : verdictOf(r) === null && partsRead(r) > 0 && !failures(r).length ? 1 : 2);
  const listed = ordered(rows, "verdict").filter((r) => r.summary);
  return listed.map((r, i) => [r, i] as const).sort(([a, i], [b, j]) => rank(a) - rank(b) || (rank(a) === 2 ? partsRead(b) - partsRead(a) : 0) || i - j)[0]?.[0] ?? null;
}

/** The line to open first: the one whose leading participant (`near`, by line) is read on the most parts, then
 *  passes, may still pass or fails, then has the highest holdout deflated Sharpe; the first line when none has one. */
export function openingLine(lines: readonly HistoryLine[], near: (line: HistoryLine) => HistoryRow | null): HistoryLine | null {
  const rank = (r: HistoryRow) => (verdictOf(r) === true ? 0 : verdictOf(r) === null && !failures(r).length ? 1 : 2);
  const found = lines.map((l) => [l, near(l)] as const).filter((x): x is readonly [HistoryLine, HistoryRow] => x[1] !== null && partsRead(x[1]) > 0);
  found.sort(([, a], [, b]) => partsRead(b) - partsRead(a) || rank(a) - rank(b) || (holdoutDsr(b) ?? -Infinity) - (holdoutDsr(a) ?? -Infinity));
  return found[0]?.[0] ?? lines[0] ?? null;
}

export type Hidden = { passes: number; fails: number; undecided: number };
/** The rows the filters hide, by verdict, in words ("3 rows hidden by the filters: 2 fail · 1 undecided"), or "". */
export function hiddenWords(n: Hidden): string {
  const total = n.passes + n.fails + n.undecided, parts = [n.passes && `${n.passes} pass`, n.fails && `${n.fails} fail`, n.undecided && `${n.undecided} undecided`].filter(Boolean);
  return total ? `${total} ${total === 1 ? "row" : "rows"} hidden by the filters: ${parts.join(" · ")}` : "";
}

/** A part's gate reading and verdict: the veto years' worst whole year (annual return at least 0 passes), the
 *  holdout's deflated Sharpe with prior trials (at least 0.5 passes); `value` null where the part has none, `ok` the
 *  part's own verdict (null undecided). Null without a summary. */
export type Gate = { value: number | null; ok: boolean | null };
export function partGate(row: HistoryRow, part: Part): Gate | null {
  const s = row.summary;
  if (!s) return null;
  return part === "veto" ? { value: s.veto.worst_annual_return, ok: s.veto.passes }
    : { value: s.holdout.deflated_sharpe_with_prior_trials, ok: s.holdout.passes };
}
/** A part's readings, which judge nothing: its annual return (the veto years' median), its MARK drawdown (the worst
 *  whole year's) and its worst day. */
export function partReadings(row: HistoryRow, part: Part): { ret: number | null; dd: number | null; day: number | null } {
  const s = row.summary;
  if (!s) return { ret: null, dd: null, day: null };
  return part === "veto" ? { ret: s.veto.median_annual_return, dd: s.veto.worst_mark_max_drawdown, day: s.veto.worst_day_return }
    : { ret: s.holdout.annual_return, dd: s.holdout.mark_max_drawdown, day: s.holdout.worst_day_return };
}

/** A summary's `missing` as short words: a veto year by its label, the control run as "control replay", the
 *  development run's and the holdout's deflated Sharpe as "development DSR" and "holdout DSR". */
export const needWords = (missing: readonly string[]): string[] =>
  missing.map((m) => m.startsWith("veto ") ? m.slice(5) : m === "control" ? "control replay" : m.replace("deflated Sharpe", "DSR"));

/** The small line under a verdict: the parts it read (passes), the parts failing (fails) or what it waits on. */
export function verdictNote(row: HistoryRow): string {
  const s = row.summary;
  if (!s) return "control replay differs";
  const short = (words: string) => words.replace("development", "dev");
  if (s.passes === true) return short((s.judged_on ?? "").replaceAll(" and ", " + "));
  if (s.passes === false) return short((["development", "veto", "holdout"] as const).filter((p) => s[p].passes === false).join(", "));
  return [...new Set(s.missing.map((m) => m.startsWith("veto ") ? "veto" : short(m.replace("deflated Sharpe", "DSR"))))].join(", ");
}

/** A column's invalid runs over the line's rows, as the line's replay count counts them, with their causes' words,
 *  most common first; a run with no contract to trade yet reads "No warm-up", as its tile does. */
export function invalidAt(line: HistoryLine, column: Column): { count: number; causes: [string, number][] } {
  const cells = line.rows.map((r) => cellAt(r, column)).filter((c): c is HistoryCell => !!c && c.status === "invalid");
  const by = new Map<string, number>();
  for (const c of cells) for (const w of c.untradable ? ["No warm-up"] : causeNames(c.causes)) by.set(w, (by.get(w) ?? 0) + 1);
  return { count: cells.length, causes: [...by].sort((a, b) => b[1] - a[1]) };
}

/** Why a part of a row is not judged, in words: an invalid run (with its causes), veto years never run since the
 *  holdout failed, one not run yet, or none. */
export function unjudged(row: HistoryRow, part: Part): { word: string; causes: string[] } {
  const s = row.summary;
  if (!s) return { word: "no verdict", causes: [] };
  const runs = part === "holdout" ? row.cells.filter((c) => c.kind === "holdout")
    : row.cells.filter((c) => c.kind === "veto" && s.missing.includes(`veto ${c.label}`));
  const bad = runs.filter((c) => c.status === "invalid" && !c.untradable);
  if (bad.length) return { word: "invalid", causes: [...new Set(bad.flatMap((c) => causeNames(c.causes)))] };
  if (part === "veto" && vetoNotRun(row)) return { word: "not run · holdout failed", causes: [] };
  // No veto segment is left to replay and none is a whole year (report/history.py's _veto): nothing to judge them on.
  if (part === "veto" && s.veto.whole_years === 0 && !s.missing.some((m) => m.startsWith("veto "))) return { word: "no whole veto year", causes: [] };
  if (part === "holdout" && runs.some((c) => c.cut)) return { word: "cut short", causes: [] };
  if (part === "holdout" && s.missing.includes("other holdouts")) return { word: "waits for other holdouts", causes: [] };
  if (part === "holdout" && s.missing.includes("holdout deflated Sharpe"))
    return { word: Math.max(s.holdout.mark_max_drawdown ?? 0, -(s.holdout.worst_day_return ?? 0)) >= 1 ? "equity reached zero" : "no deflated Sharpe", causes: [] };
  return { word: runs.length ? "not run yet" : "not replayed yet", causes: [] };
}

/** The other participants whose part is not judged because a run of it is invalid, with the causes in words, by the
 *  leading one's own rule (unjudged): its line row says so when it has no reading of that part to show. */
export function invalidElsewhere(line: HistoryLine, near: HistoryRow, part: Part): { row: HistoryRow; causes: string[] }[] {
  return line.rows.filter((r) => r !== near).flatMap((r) => {
    const u = unjudged(r, part);
    return u.word === "invalid" ? [{ row: r, causes: u.causes }] : [];
  });
}

/** What one part of a row reads under the closing rule, for the line's header: what it fails on, that it passes,
 *  or why it is not judged. A veto part whose every whole year is under the short-segment days passes on nothing
 *  judged (`why` "short years"). */
export function partReading(row: HistoryRow, part: Part): { fails: Failure[]; passes: boolean; why: string | null } {
  const s = row.summary, fails = failures(row).filter((f) => f.part === part), ok = s?.[part].passes ?? null;
  const whole = row.cells.filter((c) => c.kind === "veto" && c.whole_year && c.measures);
  const short = part === "veto" && whole.length > 0 && whole.every((c) => c.short) ? "short years" : null;
  return { fails, passes: ok === true, why: ok === true ? short : fails.length || ok !== null ? null : unjudged(row, part).word };
}
