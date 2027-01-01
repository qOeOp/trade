import { useEffect, useMemo, useState } from "react";
import { placeOf } from "../../lib/place";
import { MachineBadge } from "../../widgets/machines/MachineBadge";
import { DemoBadge } from "../../widgets/live/DemoBadge";
import { PhonePage } from "../../ui/PhoneBar";
import { Amount, Change, Contract, EntryMark, heldAside, PhoneHeading, PhoneTable, Unknown } from "../../ui/PhoneParts";
import { Contracts } from "../../ui/Contracts";
import { Side } from "../../ui/Position";
import { FormButton } from "../../ui/Field";
import { useNow } from "../../ui/hooks/useNow";
import { fixed, signed, ago, MISSING } from "../../lib/format";
import { nsMilliseconds } from "../../lib/time";
import { liveRunOf } from "../../model/liveTrading";
import { heldGap } from "../../model/liveHeld";
import { unavailableReason } from "../../model/liveLaunchText";
import { leftOpen, liveSnapshot } from "../../model/runSnapshot";
import { liveAt } from "../../model/livePlaces";
import { useLiveTrading } from "../../state/liveTrading";
import { closeRun } from "../../state/phone";
import { useTimeZone } from "../../state/timeZone";
import { pnlClass, textClass } from "../../theme/roles";
import { EquityLine, type Level } from "../../widgets/phone/EquityLine";
import { LossTrack } from "./LossTrack";
import { clock, FillLine, keep, since, StopLine, UnresolvedNotice, Version } from "./RunCards";
import { PhoneTop } from "./PhoneTop";
import { StopSheet } from "./StopSheet";

/** A Live run's page: the account now and its line against the budget and the loss threshold, the loss used, what it
 *  holds and its working orders as their native events last say, a few facts, and Request stop… at the foot, which
 *  asks first (StopSheet). Nothing else here sends anything to Live. */
export function LivePage({ id }: { id: string }) {
  const state = useLiveTrading(), run = liveRunOf(state.view.runs, id), { view, actions } = run ? liveAt(state, placeOf(run.id).machine) : state, zone = useTimeZone(), now = useNow(5000), [stopping, setStopping] = useState(false);
  useEffect(() => { if (run && actions.inspect) void actions.inspect(run.id); }, [run?.id, actions.inspect]);
  const snap = run ? liveSnapshot(run) : null, money = snap?.money ?? null;
  const points = useMemo(() => (run?.equity?.minutes ?? []).flatMap(([t, v]) => (v === null ? [] : [[t, v] as const])), [run?.equity]);
  const levels = useMemo<Level[]>(() => money ? [{ value: money.start, title: "Start" }, ...(money.stopsAt !== null ? [{ value: money.stopsAt, title: "Drawdown brake", loss: true }] : [])] : [], [money?.start, money?.stopsAt]);
  const back = { label: "Runs", onClick: closeRun };
  if (!run || !snap) return <><PhoneTop back={back} aside="Live" /><p className="p-4 text-dense text-fg-faint">{view.availability === "unavailable" ? unavailableReason(view) : "This Live run is not listed by Live."}</p></>;
  const { status, fill, held, entries, observed: seen, fills } = snap, first = points[0]?.[0];
  const unknown = <Unknown yet={snap.unwritten} />, sent = nsMilliseconds(view.notify?.lastSentNs), check = run.accountCheck;
  return (
    <>
      <PhoneTop back={back} aside={run.environment === "demo" ? "Demo" : "Live"} />
      <PhonePage>
        {run.hostState === "unresolved" && <div className="px-3 pt-3"><UnresolvedNotice run={run} /></div>}
        <div className="space-y-1 px-3 pt-3">
          <p className="flex min-w-0 flex-wrap items-baseline gap-x-2 text-dense"><Version name={run.candidate} /><MachineBadge name={placeOf(run.id).machine} silent={run.silent} /><DemoBadge environment={run.environment} /><span className={`shrink-0 ${textClass(status.tone)}`}>{status.word}</span></p>
          {run.heldAlert?.note && <p className={`text-small ${textClass(run.heldAlert.tone)}`}>{run.heldAlert.note}</p>}
          <p className="text-small text-fg-faint">{run.symbols ? <Contracts symbols={run.symbols} /> : MISSING}{first !== undefined && ` · since ${since(first * 1000, zone, now)}`}{seen !== null && ` · ${keep(`observed ${ago(seen, now)} ago`)}`}</p>
          <p className="flex flex-wrap items-center gap-x-3 gap-y-1 pt-1"><Amount value={money?.equity ?? null} /><Change amount={money?.result} ratio={money && money.result !== null ? money.result / money.start : null} /></p>
          {fill && <FillLine fill={fill} zone={zone} />}
        </div>
        {points.length > 1 && <div className="px-3 pt-3"><EquityLine points={points} levels={levels} /></div>}
        {money && <div className="px-3 pt-3"><LossTrack money={money} /></div>}
        <PhoneHeading title={held.length === 1 ? "Position" : "Positions"} aside={heldAside(held, true, snap.heldUnknown && unknown)} />
        {held.length > 0 && <PhoneTable head={["Contract", "Side", "Qty", held.length > 1 ? "Entry / Mark ≈" : "Entry", "P&L ≈"]} rows={held.flatMap((h) => [
          [<Contract symbol={h.symbol} />, <Side long={h.long} />, fixed(h.qty), <EntryMark held={h} several={held.length > 1} />, <span className={pnlClass(h.pnl, 2)}>{signed(h.pnl)}</span>],
          [<StopLine triggers={h.stops} mark={h.mark} left={leftOpen(run)} missing={heldGap(run.heldAlert, h.symbol, h.long)} />]])} />}
        <PhoneHeading title="Open orders" aside={entries.length || (snap.ordersUnknown ? unknown : "None")} />
        {entries.length > 0 && <PhoneTable head={["Type", "Side", "Qty", "Price"]} rows={entries.map((o) => [
          <span className="font-normal">{o.type}</span>, <Side long={o.buy} word={o.buy === null ? undefined : o.buy ? "Buy" : "Sell"} />, fixed(o.qty) ?? MISSING, fixed(o.trigger ?? o.price) ?? MISSING])} />}
        <p className="px-3 pt-2 text-small text-fg-faint">{snap.heldUnknown || snap.ordersUnknown ? snap.unwritten ? "The run's events are still being written." : "The run's events cannot be read. Check Binance for what it holds." : "As the run's native events last say. Binance is the account of record."}</p>
        <PhoneHeading title="Facts" />
        <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 px-3 pb-4 text-dense">
          <dt className="text-fg-muted">Account check</dt><dd className="text-right">{check ? `${check.state}${check.readAt ? ` · ${clock(Date.parse(check.readAt), zone)}` : ""}` : MISSING}</dd>
          {run.entries && <><dt className="text-fg-muted">Entries</dt><dd className={`text-right ${run.entries.open ? "" : textClass("misses")}`}>{run.entries.text}</dd></>}
          <dt className="text-fg-muted">Fills</dt><dd className="text-right tabular-nums">{fills ?? unknown}</dd>
          <dt className="text-fg-muted">Telegram last sent</dt><dd className="text-right">{view.notify?.configured ? sent !== null ? `${ago(sent, now)} ago` : "Not yet" : "Not set up"}</dd>
        </dl>
      </PhonePage>
      {/* Stop is for a run going as it should, or one that holds the account while Live cannot tell its state: its
          runner may be up (#6176). An unresolved one is reconciled on the desktop or closed at Binance. */}
      {(run.running || (run.hostState == null && run.accountOwned !== false)) && !run.stopRequested && run.hostState !== "unresolved" && actions.stop && (
        <div className="shrink-0 border-t border-line bg-island px-3 py-2">
          <FormButton icon="stop-run" className="w-full text-fail-fg" onClick={() => setStopping(true)}>Request stop…</FormButton>
        </div>
      )}
      <StopSheet run={run} open={stopping} onClose={() => setStopping(false)} />
    </>
  );
}
