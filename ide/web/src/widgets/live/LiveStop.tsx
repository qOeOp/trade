import { useEffect, useState } from "react";
import { fixed } from "../../lib/format";
import { placeOf } from "../../lib/place";
import type { LiveRun, LiveTradingActions } from "../../model/liveTrading";
import { liveSnapshot, type LiveSnapshot } from "../../model/runSnapshot";
import { FormButton } from "../../ui/Field";
import { useLiveAction } from "./LiveActionState";
import { Side } from "../../ui/Position";
import { TextButton } from "../../ui/TextButton";

/** How long a desktop stop stays armed after its first click: the second click within it sends the stop. */
const CONFIRM_MS = 10_000;
/** A Confirm stop click this soon after arming is the rest of a double click on Request stop…, not a decision. */
const SETTLE_MS = 500;

/** What a stop does to a run as its working orders and positions stand now (live/README.md, the STOP path). The
 *  phone's sheet also says where a new run starts; the desktop is where it starts, so it does not. */
export function StopEffects({ snap: { held, entries, stops, heldUnknown, ordersUnknown, holds, interrupted }, phone = false }: { snap: LiveSnapshot; phone?: boolean }) {
  // A run that holds after a restart ends without an order, and an interrupted one does not start again (live/README.md, Restarts).
  if (holds || interrupted) return (
    <ul className="list-disc space-y-2 pl-6 text-dense">
      <li>{interrupted ? "Closes nothing itself: the run was interrupted. Stop ends it or keeps it from starting again, except to finish a stop already begun."
        : "Closes nothing: the run holds what it inherited after a restart, and Stop only ends it."}</li>
      {heldUnknown && <li>What it holds now is unknown: check Binance.</li>}
      {held.map((h) => <li key={h.key}>{h.symbol} <Side long={h.long} word={h.long ? "long" : "short"} /> {fixed(h.qty)} stays open{h.mark !== null ? ` (now ≈ ${fixed(h.mark)})` : ""}{interrupted && " unless a stop already begun closes it"}. To be out of it, close it at Binance.</li>)}
      {entries.length > 0 && <li>{entries.length} other {entries.length === 1 ? "order" : "orders"} may still be open and fill: check {entries.length === 1 ? "it" : "them"} at Binance.</li>}
      {ordersUnknown && <li>Which orders are open now is unknown: check Binance.</li>}
      <li>{interrupted ? "If the run is left unresolved, even with nothing open, it holds its place on the account: close and cancel what is open at Binance"
        : "While anything is open at Binance the run is left unresolved and holds its place on the account: close and cancel it there"}, then reconcile the run. It cannot be resumed.</li>
    </ul>
  );
  return (
    <ul className="list-disc space-y-2 pl-6 text-dense">
      <li>Stops new entries and cancels its entry orders. {entries.length ? `${entries.length} open now.` : ordersUnknown ? "Whether any is open now is unknown." : "It has none open now."}</li>
      {heldUnknown && <li>Closes any position it holds at market, one attempt. What it holds now is unknown: check Binance.</li>}
      {held.map((h) => <li key={h.key}>Closes {h.symbol} <Side long={h.long} word={h.long ? "long" : "short"} /> {fixed(h.qty)} at market{h.mark !== null ? ` (now ≈ ${fixed(h.mark)})` : ""}, one attempt.</li>)}
      {stops.map((o) => <li key={o.key}>Keeps the protective stop at {fixed(o.trigger)} until the position is flat.</li>)}
      <li>The run ends once Binance shows the account flat. It cannot be resumed{phone ? "; a new run starts from the desktop" : ""}.
        If the close is refused, the run is left unresolved and Telegram tells you.</li>
    </ul>
  );
}

type StopRequest = ReturnType<typeof useStopRequest>;

/** A desktop stop in two clicks, inline (no dialog): the first arms it and shows what stopping does, the second
 *  within CONFIRM_MS sends it, but not within SETTLE_MS of the first; otherwise it disarms. Switching runs disarms it
 *  too. */
export function useStopRequest(run: LiveRun | null, actions: LiveTradingActions) {
  const action = useLiveAction(), [armed, setArmed] = useState<{ id: string; at: number } | null>(null);
  const on = run !== null && armed?.id === run.id;
  useEffect(() => {
    if (!on) return;
    const timer = window.setTimeout(() => setArmed(null), CONFIRM_MS);
    return () => window.clearTimeout(timer);
  }, [on]);
  // A stop Live has recorded is not asked again: the run is stopping until the account is flat.
  const stopping = run?.stopRequested === true && !run.ended, disabled = !run || !actions.stop || run.ended || action.busy || stopping;
  return {
    run, armed: on && !disabled, busy: action.busy, stopping, failed: action.failed, disabled,
    arm: () => setArmed(run ? { id: run.id, at: Date.now() } : null), cancel: () => setArmed(null),
    confirm: () => {
      if (!run || !on || Date.now() - armed!.at < SETTLE_MS) return;
      setArmed(null); void action.submit(() => actions.stop?.(run.id));
    },
  };
}

/** Request stop…, or, once armed, Confirm stop and then Cancel, so the button under the pointer after the first click
 *  is Cancel. */
export function StopButtons({ stop }: { stop: StopRequest }) {
  if (!stop.armed) return <TextButton size="form" disabled={stop.disabled} onClick={stop.arm}>{stop.busy ? "Submitting stop…" : stop.stopping ? "Stopping…" : "Request stop…"}</TextButton>;
  return <span className="inline-flex items-center gap-2">
    <FormButton icon="stop-run" className="text-fail-fg" onClick={stop.confirm}>Confirm stop</FormButton>
    <TextButton size="form" onClick={stop.cancel}>Cancel</TextButton>
  </span>;
}

/** While armed, what stopping the run does now, from its native events as they last stand. */
export function StopPanel({ stop }: { stop: StopRequest }) {
  if (!stop.armed || !stop.run) return null;
  const { machine } = placeOf(stop.run.id);
  // named: the launch page of another version can be drawn under it
  const title = `Stop ${stop.run.candidate}${machine ? ` on ${machine}` : ""}?`;
  return <section role="alert" aria-label={title} className="space-y-2 border-l-2 border-fail pl-2">
    <h3 className="text-dense font-semibold text-fail-fg">{title}</h3>
    <StopEffects snap={liveSnapshot(stop.run)} />
    <p className="pb-2 text-small text-fg-muted">Confirm stop within {CONFIRM_MS / 1000} seconds sends it; otherwise nothing is sent.</p>
  </section>;
}
