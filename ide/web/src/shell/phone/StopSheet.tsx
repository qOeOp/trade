import { useState, type ReactNode } from "react";
import { FormButton } from "../../ui/Field";
import { HoldButton } from "../../ui/HoldButton";
import { Sheet } from "../../ui/Sheet";
import { useLiveAction, LiveActionFailure } from "../../widgets/live/LiveActionState";
import { StopEffects } from "../../widgets/live/LiveStop";
import { Icon } from "../../icons/Icon";
import { placeOf } from "../../lib/place";
import { MachineBadge } from "../../widgets/machines/MachineBadge";
import { fixed } from "../../lib/format";
import type { LiveRun } from "../../model/liveTrading";
import { liveSnapshot, type LiveSnapshot } from "../../model/runSnapshot";
import { useLiveTrading } from "../../state/liveTrading";
import { Version } from "./RunCards";

type Step = { text: ReactNode; state: "done" | "doing" | "todo" | "failed" };
const ICON = { done: "passed", doing: "loading", todo: "untested", failed: "failed" } as const;
const TONE = { done: "meets", doing: "recommended", todo: "fg-faint", failed: "fail" } as const;

/** Where a requested stop is, from the request and the run as Live reads it again. */
function steps(run: LiveRun, outcome: string | undefined, { held, entries, heldUnknown, ordersUnknown, holds, interrupted, status }: LiveSnapshot): Step[] {
  const refused = outcome === "refused", ended = run.ended, unresolved = status.word === "Unresolved";
  const asked: Step = { text: refused ? "Stop refused by Live" : outcome === "no_reply" ? "Stop · No reply received" : "Stop requested",
    state: refused || outcome === "no_reply" ? "failed" : outcome === "effect_recorded" ? "done" : "doing" };
  if (holds || interrupted) return [asked, { text: "Closes nothing: close what is still open at Binance yourself", state: "todo" },
    { text: unresolved ? "Unresolved: reconcile on the desktop" : "The run ends", state: unresolved ? "failed" : ended ? "done" : "todo" }];
  return [
    asked,
    { text: "Entry orders cancelled", state: refused ? "todo" : entries.length || ordersUnknown ? "doing" : "done" },
    ...heldUnknown ? [{ text: "Closing what it holds, which is unknown", state: refused ? "todo" : unresolved ? "failed" : "doing" } satisfies Step] : [],
    ...held.map((h): Step => ({ text: <>Closing {h.symbol} {h.long ? "long" : "short"} {fixed(h.qty)}</>, state: refused ? "todo" : unresolved ? "failed" : "doing" })),
    { text: unresolved ? "Unresolved: reconcile on the desktop" : "The run ends when the account is flat", state: unresolved ? "failed" : ended ? "done" : "todo" },
  ];
}

/** The sheet Request stop… opens: what stopping does now, held for 1.5 s to send; then where the stop is. Each opening
 *  starts at the question again unless a stop is on its way or had no reply (Send again is here), so a refused stop can
 *  be held again; a stop Live has recorded is not asked again. */
export function StopSheet({ run, open, onClose }: { run: LiveRun; open: boolean; onClose: () => void }) {
  const { view, actions } = useLiveTrading(), action = useLiveAction(), [sent, setSent] = useState(false), [wasOpen, setWasOpen] = useState(open);
  const request = [...view.requests].reverse().find((r) => r.action === "stop" && r.target.run_id === run.id);
  if (open !== wasOpen) { setWasOpen(open); if (open) setSent(action.busy || request?.outcome === "no_reply"); }
  const snap = liveSnapshot(run);
  const send = () => { setSent(true); void action.submit(() => actions.stop?.(run.id)); };
  return (
    <Sheet open={open} onClose={onClose} title={sent ? "Stopping the Live run" : "Stop this Live run?"}>
      <div className="space-y-3 px-4 pb-4">
        <div>
          <h2 className="text-h2 font-semibold">{sent ? "Stopping the Live run" : "Stop this Live run?"}</h2>
          <p className="mt-1 flex items-center gap-2 text-dense"><Version name={run.candidate} /><MachineBadge name={placeOf(run.id).machine} silent={run.silent} /></p>
        </div>
        {sent ? <>
          <ul className="space-y-2 text-dense">
            {steps(run, request?.outcome, snap).map((s, i) => (
              <li key={i} className="flex gap-2"><span className="mt-0.5 shrink-0"><Icon name={ICON[s.state]} tone={TONE[s.state]} /></span>
                <span className={s.state === "todo" ? "text-fg-muted" : ""}>{s.text}{s.state === "failed" && request?.code ? ` (${request.code})` : ""}</span></li>
            ))}
          </ul>
          <LiveActionFailure failed={action.failed} />
          {request?.outcome === "no_reply" && <FormButton className="w-full" disabled={!actions.resend || action.busy}
            onClick={() => void action.submit(() => actions.resend?.(request.request_id))}>{action.busy ? "Sending…" : "Send again"}</FormButton>}
          <p className="text-small text-fg-faint">You can close this. Telegram tells you when the run has ended.</p>
          <FormButton className="w-full" onClick={onClose}>Close</FormButton>
        </> : <>
          <StopEffects phone snap={snap} />
          <HoldButton onHeld={send} disabled={!actions.stop || run.ended || run.stopRequested || action.busy}>Hold to stop</HoldButton>
          <FormButton className="w-full" onClick={onClose}>Cancel</FormButton>
        </>}
      </div>
    </Sheet>
  );
}
