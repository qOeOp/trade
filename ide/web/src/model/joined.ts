// A chain of paper runs (chain.ts) as one journal for the Runs page: the earlier runs' lines first, their
// order and position ids namespaced by run so they never meet the next run's (each run's account numbers
// them afresh), a `restart` line between two runs saying how the earlier one ended (ending.ts) and standing
// for the later one's `started` line, then the latest run's other lines as its stream has them (a live
// stream resumes from those alone). Bars and closes follow on. The account carries on from run to
// run: each later run's equity is scaled to start where the one before it ended, so the path never
// jumps back to the starting balance; the return compounds, the deepest drawdown is the joined path's from
// the first starting balance, funding adds up and the start is the first run's.
import { brief, clockSpan, amount } from "../lib/format";
import type { Readings, PaperRun, Seal } from "../lib/paperApi";
import type { JournalLine, RuntimeFailure } from "../lib/journal";
import { START } from "./chain";
import { ending } from "./ending";

/** What a stream holds of one run: the Runs page's Stream has these and more; an earlier run of a chain
 *  carries the listing's verdict on it (`status`) as well. */
export type Piece = {
  /** The run it is of (lib/paperApi.ts runKey). */
  key: string; lines: JournalLine[]; bars: JournalLine[]; closes: Record<string, [number, number][]>;
  readings: Readings | null; seal: Seal | null; failures: RuntimeFailure[]; status?: PaperRun["status"];
};

const IDS = ["position_id", "client_order_id", "venue_order_id", "trade_id", "opening_order_id", "closing_order_id", "parent_order_id", "order_list_id"] as const;

/** `line` with its ids as `<run>/<id>`; a line with none is itself. */
export function namespaced(line: JournalLine, run: string): JournalLine {
  let out: JournalLine | null = null;
  for (const key of IDS) {
    const id = line[key];
    if (id == null || id === "") continue;
    out ??= { ...line };
    out[key] = `${run}/${String(id)}`;
  }
  if (Array.isArray(line.linked_order_ids)) (out ??= { ...line }).linked_order_ids = line.linked_order_ids.map((id) => `${run}/${String(id)}`);
  return out ?? line;
}
const renamed = new WeakMap<JournalLine[], JournalLine[]>();  // an earlier run's lines are final: renamed once
const namespacedLines = (p: Piece) => {
  let found = renamed.get(p.lines);
  if (!found) renamed.set(p.lines, (found = p.lines.map((l) => namespaced(l, p.key))));
  return found;
};

type Kept = WeakMap<JournalLine[], { from: readonly unknown[]; value: JournalLine[] }>;
const keptLines: Kept = new WeakMap(), keptBars: Kept = new WeakMap();
/** What `build` gave for `key` last time when each of `from` is as it was then, else `build()`. */
function kept(found: Kept, key: JournalLine[], from: readonly unknown[], build: () => JournalLine[]): JournalLine[] {
  const last = found.get(key);
  if (last && last.from.length === from.length && last.from.every((x, i) => x === from[i])) return last.value;
  const value = build();
  found.set(key, { from, value });
  return value;
}

const startOf = (p: Piece) => amount(p.readings?.starting_balance_usdt) ?? START;
const endOf = (p: Piece) => amount(p.seal?.final_equity_usdt ?? p.readings?.final_equity_usdt) ?? p.readings?.equity.at(-1)?.[1] ?? null;
const startedNs = (p: Piece) => p.readings?.started_ns ?? p.seal?.started_ns ?? p.lines[0]?.wall_ns ?? null;

/** The deepest fall of `path` below its running peak, from `start`. */
export function deepestDrawdown(path: readonly (readonly [number, number])[], start: number): number {
  let peak = start, deepest = 0;
  for (const [, v] of path) { peak = Math.max(peak, v); deepest = Math.max(deepest, 1 - v / peak); }
  return deepest;
}

/** The line between two runs: when the first stopped, when the next started, how the first ended and the
 *  next run's contracts (its own `started` line leaves the joined journal). */
function restart(stopped: Piece, started: Piece): JournalLine {
  const from = stopped.seal?.stopped_ns ?? stopped.lines.at(-1)?.wall_ns ?? 0, to = startedNs(started) ?? from;
  const { gap, lead, resumed, again } = ending({ status: stopped.status ?? null, seal: stopped.seal });
  const symbols = started.lines.find((l) => l.kind === "started")?.symbols ?? null;
  return { kind: "restart", wall_ns: to, from_ns: from, to_ns: to, stopped: stopped.key, started: started.key,
           stop_reason: stopped.seal?.stop_reason ?? null, gap, lead, resumed, again: again(brief(clockSpan(from / 1e6, to / 1e6))), symbols };
}
/** A run's lines without its `started` line, which the restart line before it stands for. */
const unstarted = (lines: JournalLine[]) => { const i = lines.findIndex((l) => l.kind === "started"); return i < 0 ? lines : [...lines.slice(0, i), ...lines.slice(i + 1)]; };

/** `current` with the `earlier` runs of its chain (oldest first, each loaded whole) before it. */
export function joined<T extends Piece>(earlier: readonly Piece[], current: T): T {
  if (!earlier.length) return current;
  const all = [...earlier, current], first = startOf(all[0]!);
  // Each run's scale: its start maps to where the run before it ended.
  const scale: number[] = [];
  let carried = first;
  for (const p of all) { scale.push(carried / startOf(p)); carried = (endOf(p) ?? startOf(p)) * scale.at(-1)!; }
  // A live stream gives `current` new readings every bar but keeps its lines and bars when a frame adds none
  // (paperStream.ts): the joined ones are kept as well, so what reads them by identity (trades) is not redone.
  const restarts = earlier.map((p, k) => restart(p, all[k + 1]!));
  const lines = kept(keptLines, current.lines, [...earlier.map((p) => p.lines), JSON.stringify(restarts)],
    () => earlier.flatMap((p, k) => [...(k ? unstarted(namespacedLines(p)) : namespacedLines(p)), restarts[k]!]).concat(unstarted(current.lines)));
  const bars = kept(keptBars, current.bars, earlier.map((p) => p.bars), () => [...earlier.flatMap((p) => p.bars), ...current.bars]);
  const closes: Record<string, [number, number][]> = {};
  for (const p of all) for (const [symbol, found] of Object.entries(p.closes)) closes[symbol] = [...(closes[symbol] ?? []), ...found];
  const final = all.some((p) => endOf(p) !== null) ? carried : null, finalText = final === null ? null : final.toFixed(10);
  const equity = all.flatMap((p, k) => (p.readings?.equity ?? []).map(([t, v]) => [t, v * scale[k]!] as [number, number]));
  const total = final === null ? null : final / first - 1, drawdown = deepestDrawdown(equity, first);
  const sum = (pick: (p: Piece) => number) => all.reduce((n, p) => n + pick(p), 0);
  const started = startedNs(all[0]!);
  const readings: Readings | null = current.readings && {
    ...current.readings,
    last_bar_ns: Math.max(...all.map((p) => p.readings?.last_bar_ns ?? 0)) || null,
    equity, starting_balance_usdt: all[0]!.readings?.starting_balance_usdt ?? String(first), final_equity_usdt: finalText,
    total_return: total, max_drawdown: drawdown, funding_usdt: String(sum((p) => amount(p.readings?.funding_usdt) ?? 0)), started_ns: started,
  };
  const seal: Seal | null = current.seal && {
    ...current.seal, final_equity_usdt: finalText, total_return: total, max_drawdown: drawdown,
    started_ns: started,
  };
  return {
    ...current, lines, bars, closes, readings, seal,
    failures: [...earlier.flatMap((p) => p.failures), ...current.failures],
  };
}
