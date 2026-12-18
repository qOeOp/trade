import type { ReactNode } from "react";
import type { HistoryLine, HistoryRow } from "../../lib/historyApi";
import { binding, closest, commonPrefix, shortName } from "../../model/historyLine";
import { verdictCounts } from "../../model/historyReading";
import { HistoryTile } from "../../ui/HistoryTile";
import { Tip } from "../../ui/Tip";
import { activates } from "../../ui/activates";
import { Meter } from "./Meter";

/** The id of a line's section, for the overview to scroll to. */
export const sectionId = (line: string) => `history-${line}`;

/** GitHub-style box parts, on the IDE's tokens: a hairline box with a small radius, its raised header bar, a small
 *  uppercase caption, a muted pill, and a stat chip (a bold number, then its muted unit). */
export const BOX = "rounded-card border border-card-border";
export const BAR = "flex min-w-0 items-center gap-2 rounded-t-card border-b border-card-border bg-island-alt px-3";
const Caption = ({ children }: { children: ReactNode }) => <span className="truncate text-small font-semibold tracking-wider text-fg-muted uppercase">{children}</span>;
export const Pill = ({ children }: { children: ReactNode }) =>
  <span className="shrink-0 rounded-full border border-card-border px-2 text-small text-fg-muted">{children}</span>;
export const Chip = ({ value, unit, tone = "text-fg" }: { value: ReactNode; unit: string; tone?: string }) => (
  <span className="inline-flex h-7 shrink-0 items-center gap-1.5 rounded-badge border border-card-border px-2 tabular-nums whitespace-nowrap">
    <span className={`font-semibold ${tone}`}>{value}</span><span className="text-fg-faint">{unit}</span></span>
);

/** A line's answer in words: whether any participant meets the targets. */
function answer(line: HistoryLine): { text: string; tone: string } {
  const c = verdictCounts(line);
  if (!line.targets) return { text: "No targets set", tone: "text-fg-muted" };
  if (c.meets) return { text: `${c.meets} of ${line.rows.length} meet the targets`, tone: "text-meets-fg" };
  return c.undecided ? { text: "None meets yet", tone: "text-misses-fg" } : { text: "No participant meets the targets", tone: "text-misses-fg" };
}

/** One line as a card: its name and state, its answer, its counts as chips, then its closest participant among the rows
 *  its table lists (`off`: hidden by the filters), that participant's lowest return and deepest drawdown as target
 *  meters, each with the part it comes from. A click scrolls to the line's section. */
function LineCard({ line, off }: { line: HistoryLine; off: (r: HistoryRow) => boolean }) {
  const near = closest(line, line.rows.filter((r) => !off(r))), s = near?.summary, t = line.targets, p = line.progress, c = verdictCounts(line);
  const b = near ? binding(near) : { ret: null, dd: null }, a = answer(line);
  const verdict = !s ? null : s.meets_targets === true ? <span className="font-semibold text-meets-fg">Meets</span>
    : s.meets_targets === false ? <span className="font-semibold text-misses-fg">Misses</span> : <span className="text-fg-muted">Undecided</span>;
  const reading = (label: string, x: { part: string; value: number } | null, kind: "return" | "DD", target: number | null | undefined) => (
    <div className="flex h-9 min-w-0 items-center gap-3 border-t border-line px-3">
      <span className="w-28 shrink-0 text-fg-faint">{label}</span>
      {x ? <><Meter value={x.value} target={target} kind={kind} track={88} /><span className="truncate text-small text-fg-faint">{x.part}</span></> : <span className="text-fg-ghost">–</span>}
    </div>
  );
  return (
    <div {...activates(() => document.getElementById(sectionId(line.line))?.scrollIntoView({ block: "start" }))}
         className={`${BOX} min-w-0 flex-1 basis-[480px] cursor-pointer transition-colors outline-none hover:border-line-strong focus-visible:border-focus`}>
      <div className={`${BAR} h-10`}><span className="truncate text-ui font-semibold">{line.line}</span><Pill>{line.closed ? "Closed" : "Closing"}</Pill></div>
      <div className="space-y-2 p-3">
        <div className={`truncate font-semibold ${a.tone}`}>{a.text}</div>
        <div className="flex flex-wrap gap-2">
          <Chip value={c.meets} unit="meet" tone="text-meets-fg" /><Chip value={c.misses} unit="miss" tone="text-misses-fg" />
          <Chip value={c.undecided} unit="undecided" tone="text-fg-muted" /></div>
        <div className="flex flex-wrap gap-2"><Chip value={line.participants} unit="participants" />
          {p && <Chip value={`${p.with_run}/${p.segments}`} unit="replayed" />}
          {p && <Chip value={p.invalid} unit="invalid" tone={p.invalid ? "text-fail-fg" : "text-fg-muted"} />}
        </div>
        <div className={`${BOX} mt-3`}>
          <div className="flex h-8 min-w-0 items-center gap-2 px-3"><Caption>Closest participant</Caption><span className="flex-1" />
            {near ? <><Tip content={near.candidate ?? near.source_sha256}><span className="truncate font-semibold">{shortName(near, commonPrefix(line.rows.map((r) => r.candidate)))}</span></Tip>{verdict}</>
              : <span className="text-fg-ghost">{t ? "none yet" : "no targets set"}</span>}</div>
          {reading("Lowest return", b.ret, "return", t?.annual_return)}
          {reading("Deepest DD", b.dd, "DD", t?.max_drawdown)}
        </div>
      </div>
    </div>
  );
}

/** A legend entry: its sample in a fixed box, so the words of every entry start on one edge, then what it means. */
const Key = ({ sample, children }: { sample: ReactNode; children: ReactNode }) =>
  <div className="flex min-w-0 items-center gap-3"><span className="flex w-14 shrink-0 justify-center">{sample}</span><span className="min-w-0">{children}</span></div>;

/** What the marks mean, once for the page, as a grid. */
function Legend({ shortDays }: { shortDays: number }) {
  return (
    <div className="mt-4 grid grid-cols-[repeat(auto-fill,minmax(296px,1fr))] gap-x-6 gap-y-2 text-small text-fg-faint">
      <Key sample={<span className="relative inline-block h-1.5 w-10 rounded-xs bg-grid"><span className="absolute -inset-y-[3px] left-1/2 w-px bg-fg-muted" /></span>}>the target, at mid-track</Key>
      <Key sample={<span className="h-1.5 w-10 rounded-xs bg-meets" />}>holds: return past it, DD under it</Key>
      <Key sample={<span className="h-1.5 w-10 rounded-xs bg-misses" />}>short of the target</Key>
      <Key sample={<span>★</span>}>a read segment meeting both</Key>
      <Key sample={<HistoryTile small step={2} quiet={false} short={false} meets={false} partial>part</HistoryTile>}>part of a year</Key>
      <Key sample={<HistoryTile small step={null} quiet={false} short meets={false} partial={false}>short</HistoryTile>}>under {shortDays} days, not counted</Key>
      <Key sample={<HistoryTile small step={null} quiet invalid short={false} meets={false} partial={false}>Invalid</HistoryTile>}>invalid run, its cause under</Key>
    </div>
  );
}

/** "Does any participant meet the targets?": one card per line, as many to a row as the pane holds, a short last row widening its cards to the edge, then the legend. */
export function Overview({ lines, shortDays, off }: { lines: readonly HistoryLine[]; shortDays: number; off: (r: HistoryRow) => boolean }) {
  return (
    <section className="sticky left-0 w-[100cqw] px-3 pt-3 pb-6">
      <h3 className="mb-3 text-ui font-semibold">Does any participant meet the targets?</h3>
      <div className="flex flex-wrap gap-3">{lines.map((l) => <LineCard key={l.line} line={l} off={off} />)}</div>
      <Legend shortDays={shortDays} />
    </section>
  );
}
