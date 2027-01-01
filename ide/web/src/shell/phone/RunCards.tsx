import { fixed, ago, MISSING } from "../../lib/format";
import { runKey, runName, type PaperRun } from "../../lib/paperApi";
import { clockTime, displayDay, zoneOffset, type TimeZone } from "../../lib/time";
import { contracts } from "../../model/contracts";
import { heldGap, heldGapLine, type HeldGap } from "../../model/liveHeld";
import type { LiveRun } from "../../model/liveTrading";
import { away, leftOpen, liveSnapshot, paperEquity, paperHeld, paperIssues, unresolvedLine, type Fill } from "../../model/runSnapshot";
import { Amount, Change, PhoneCard, PhoneNotice } from "../../ui/PhoneParts";
import { HeldLine, Side } from "../../ui/Position";
import { health } from "../../widgets/runs/RunTile";
import { textClass } from "../../theme/roles";
import { openRun } from "../../state/phone";
import { useTimeZone } from "../../state/timeZone";
import { LossTrack } from "./LossTrack";
import { placeOf } from "../../lib/place";
import { MachineBadge } from "../../widgets/machines/MachineBadge";
import { DemoBadge } from "../../widgets/live/DemoBadge";

export const clock = (ms: number, zone: TimeZone) => `${clockTime(ms, zone)} ${zoneOffset(ms, zone)}`;
/** A moment with its day (MM-DD) when it is not today's: 11-09 03:12 UTC. */
export const since = (ms: number, zone: TimeZone, now = Date.now()) =>
  displayDay(ms, zone) === displayDay(now, zone) ? clock(ms, zone) : `${displayDay(ms, zone).slice(5)} ${clock(ms, zone)}`;
/** A phrase whose words stay on one line: its spaces made non-breaking. */
export const keep = (text: string) => text.replace(/ /g, "\u00a0");

/** A version's name, its revision faint, as the desktop's run picker writes it. */
export const Version = ({ name }: { name: string | null }) => {
  const [title = MISSING, revision] = (name ?? MISSING).split("@");
  return <span className="min-w-0 truncate font-semibold">{title}{revision && <span className="font-normal text-fg-faint">@{revision}</span>}</span>;
};

/** The last fill on one line: when, its side, size and price. */
export const FillLine = ({ fill, zone }: { fill: Fill; zone: TimeZone }) => (
  <p className="text-dense text-fg-muted">Last fill {clock(fill.ms, zone)} · <Side long={fill.buy} word={fill.buy === null ? undefined : fill.buy ? "Buy" : "Sell"} /> <span className="text-fg">{keep(`${fixed(fill.qty) ?? MISSING} @ ${fixed(fill.px) ?? MISSING}`)}</span></p>
);

/** A Live run left unresolved: what it left open and where to deal with it (the phone does not close it). */
export function UnresolvedNotice({ run }: { run: LiveRun }) {
  return <PhoneNotice tone="fail">{unresolvedLine(run)}. Reconcile it on the desktop, or close it in the Binance app.</PhoneNotice>;
}

/** A held position's protection: each stop's trigger (nearest first) and how far the nearest is from the mark, or
 *  that it has none. `left`: no runner is there to manage it (leftOpen). */
export function StopLine({ triggers, mark, left, missing = null }: { triggers: readonly number[]; mark: number | null; left: boolean; missing?: HeldGap | null }) {
  if (missing) return <p className="text-small font-medium text-fail-fg">{heldGapLine(missing)}</p>;
  const gap = triggers.length ? away(triggers[0]!, mark) : null, several = triggers.length > 1;
  const text = `${several ? `${triggers.length} stops` : "Stop"} ${triggers.map((t) => fixed(t)).join(" / ")}${gap !== null ? ` · ${several ? "nearest " : ""}${(gap * 100).toFixed(1)}% away` : ""}`;
  return <p className={`text-small ${triggers.length ? "text-fg-faint" : "text-fail-fg"}`}>{triggers.length ? text : "No protective stop"}{left && " · left open at Binance"}</p>;
}

/** A Live run on the Runs tab: its state, the account now, the last fill, the loss threshold used, and what it holds
 *  with the stop protecting it. */
export function LiveCard({ run, now }: { run: LiveRun; now: number }) {
  const zone = useTimeZone(), { status, money, fill, held, heldUnknown, unwritten, observed: seen } = liveSnapshot(run);
  return (
    <PhoneCard label={`${run.environment === "demo" ? "Demo" : "Live"} run ${run.candidate}`} onClick={() => openRun({ kind: "live", id: run.id })}>
      <div className="space-y-1 px-3 pb-3 pt-2 pr-6">
        <p className="flex min-w-0 flex-wrap items-baseline gap-x-2 text-dense"><Version name={run.candidate} /><MachineBadge name={placeOf(run.id).machine} silent={run.silent} /><DemoBadge environment={run.environment} /><span className={`shrink-0 ${textClass(status.tone)}`}>{status.word}</span></p>
        {run.heldAlert?.note && <p className={`text-small ${textClass(run.heldAlert.tone)}`}>{run.heldAlert.note}</p>}
        <p className="truncate text-small text-fg-faint">{run.environment === "demo" ? "Demo" : "Live"} · {run.symbols ? contracts(run.symbols) : MISSING}{seen !== null && ` · ${run.ended ? `ended ${clock(seen, zone)}` : `observed ${ago(seen, now)} ago`}`}</p>
        <p className="flex flex-wrap items-center gap-x-3 gap-y-1 pt-1"><Amount value={money?.equity ?? null} /><Change amount={money?.result} ratio={money && money.result !== null ? money.result / money.start : null} /></p>
        {fill && <FillLine fill={fill} zone={zone} />}
      </div>
      {money && money.room !== null && run.running && <div className="border-t border-line px-3 py-2"><LossTrack money={money} /></div>}
      {heldUnknown && <p className={`border-t border-line px-3 py-2 text-small ${unwritten ? "text-fg-faint" : textClass("misses")}`}>{unwritten ? "Positions not known yet: the run's events are being written" : "Positions unknown: the run's events cannot be read"}</p>}
      {held.map((h) => (
        <div key={h.key} className="space-y-0.5 border-t border-line px-3 py-2">
          <HeldLine held={h} />
          <StopLine triggers={h.stops} mark={h.mark} left={leftOpen(run)} missing={heldGap(run.heldAlert, h.symbol, h.long)} />
        </div>
      ))}
    </PhoneCard>
  );
}

/** A paper run on the Runs tab: its state, equity and return, what it holds and what needs a look. */
export function PaperCard({ run, now }: { run: PaperRun; now: number }) {
  const zone = useTimeZone(), h = health(run, now, zone), money = paperEquity(run), held = paperHeld(run), issues = paperIssues(run);
  const bar = run.readings?.last_bar_ns != null ? run.readings.last_bar_ns / 1e6 : null;
  return (
    <PhoneCard label={`Paper ${runName(run)}`} onClick={() => openRun({ kind: "paper", id: runKey(run) })}>
      <div className="space-y-1 px-3 pb-3 pt-2 pr-6">
        <p className="flex min-w-0 items-baseline gap-2 text-dense"><Version name={run.candidate} /><span className={`shrink-0 ${textClass(h.tone)}`}>{h.text}</span></p>
        <p className="truncate text-small text-fg-faint">Paper {runName(run)} · {contracts(run.symbols)}{bar !== null && ` · last bar ${clock(bar, zone)}`}</p>
        <p className="flex flex-wrap items-center gap-x-3 gap-y-1 pt-1"><Amount value={money.equity} size="medium" /><Change ratio={money.ret} /></p>
      </div>
      {(held.length > 0 || issues.length > 0) && (
        <div className="space-y-0.5 border-t border-line px-3 py-2">
          {held.map((p) => <HeldLine key={p.key} held={p} />)}
          {issues.length > 0 && <p className="text-small">{issues.map((i, k) => <span key={i.text} className={textClass(i.tone)}>{k ? " · " : ""}{i.text}</span>)}</p>}
        </div>
      )}
    </PhoneCard>
  );
}
