import type { HistoryLine } from "../../lib/historyApi";
import { meter, pctTo } from "../../model/historyLine";
import { verdictCounts } from "../../model/historyReading";
import { useNarrow } from "./narrow";

/** One line of a target meter: a track with the target at its middle, filled in the meets colour when the target
 *  holds and in the misses colour when it is short, then the reading. A return must pass the middle; a drawdown must
 *  stop short of it. The track leads, so a column's tracks start on the edge its head starts on and their target ticks
 *  form one vertical line; the readings follow left-aligned in a fixed slot, so a part's name after them lines up too.
 *  A narrow pane (narrow.ts) shortens the label and the track; `track` sets the track's own width. */
export function Meter({ value, target, kind, track: wide }: { value: number | null | undefined; target: number | null | undefined; kind: "return" | "DD"; track?: number }) {
  const narrow = useNarrow(), track = wide ?? (narrow ? 40 : 56);
  const label = <>{kind === "DD" && <span className="text-small text-fg-faint">DD </span>}{pctTo(value, 1)}</>;
  const slot = `${narrow ? "w-16" : "w-[72px]"} shrink-0 whitespace-nowrap`;
  if (value == null) return <span className="flex h-[18px] items-center gap-2"><span className="shrink-0" style={{ width: track }} /><span className={`${slot} text-fg-ghost`}>{pctTo(null, 1)}</span></span>;
  if (target == null) return <span className="flex h-[18px] items-center gap-2"><span className="shrink-0" style={{ width: track }} /><span className={slot}>{label}</span></span>;
  const { fill, ok } = meter(value, target, kind);
  return (
    <span className="flex h-[18px] items-center gap-2">
      <span className="relative h-1.5 shrink-0 rounded-xs bg-grid" style={{ width: track }}>
        <span className={`absolute inset-y-0 left-0 rounded-xs ${ok ? "bg-meets" : "bg-misses"}`} style={{ width: `${fill * 100}%` }} />
        <span className="absolute -inset-y-[3px] left-1/2 w-px bg-fg-muted" />
      </span>
      <span className={`${slot} ${ok ? "text-fg" : "text-misses-fg"}`}>{label}</span>
    </span>
  );
}

/** A bar of shares, each a class and a count, over the grid colour. */
function Shares({ parts, total, width }: { parts: readonly [string, number][]; total: number; width: number }) {
  return (
    <span className="inline-flex h-2 shrink-0 overflow-hidden rounded-xs bg-grid" style={{ width }}>
      {parts.filter(([, n]) => n > 0).map(([cls, n]) => <span key={cls} className={cls} style={{ width: `${(n / Math.max(1, total)) * 100}%` }} />)}
    </span>
  );
}

/** The line's verdicts as shares: meeting, missing, undecided. */
export function VerdictBar({ line, width = 80 }: { line: HistoryLine; width?: number }) {
  const c = verdictCounts(line);
  return <Shares parts={[["bg-meets", c.meets], ["bg-misses", c.misses], ["bg-line-strong", c.undecided]]} total={line.rows.length} width={width} />;
}

/** The line's planned segments: those with a valid run, those invalid, the rest not run yet. */
export function ProgressBar({ line, width = 80 }: { line: HistoryLine; width?: number }) {
  const p = line.progress;
  if (!p) return null;
  return <Shares parts={[["bg-fg-muted", p.with_run - p.invalid], ["bg-fail", p.invalid]]} total={p.segments} width={width} />;
}

/** The line's verdicts counted, in their colours. */
export function Counts({ line, words = false }: { line: HistoryLine; words?: boolean }) {
  const c = verdictCounts(line);
  return words
    ? <span><span className="font-semibold text-meets-fg">{c.meets}</span> meet <span className="font-semibold text-misses-fg">{c.misses}</span> miss <span className="font-semibold text-fg-muted">{c.undecided}</span> undecided</span>
    : <span className="text-fg-muted"><span className="font-semibold text-meets-fg">{c.meets}</span> · <span className="font-semibold text-misses-fg">{c.misses}</span> · <span className="font-semibold">{c.undecided}</span></span>;
}
