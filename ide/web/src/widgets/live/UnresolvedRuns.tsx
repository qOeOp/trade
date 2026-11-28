import { useState } from "react";
import { liveStatus, unresolvedLine } from "../../model/runSnapshot";
import { useLiveTrading } from "../../state/liveTrading";
import { showLiveRun } from "../../state/liveWorkspace";
import { showToolWindow, useOnRunsPage } from "../../state/shell";
import { useShown } from "../../state/shown";
import { Notice } from "../../ui/Notice";
import { TextButton } from "../../ui/TextButton";

/** On the desktop, where the user arrives: each Live run left unresolved (what it left open), with the way to its
 *  Recovery, as the phone's Runs tab says it (shell/phone/RunCards.tsx UnresolvedNotice) and sends the owner here;
 *  not over the run itself while the Runs page shows it. */
export function UnresolvedRuns() {
  const { view } = useLiveTrading(), [closed, setClosed] = useState<ReadonlySet<string>>(new Set());
  const { stage, liveRun } = useShown(), shown = useOnRunsPage() && stage === "live" ? liveRun?.id : undefined;
  return view.runs.filter((r) => liveStatus(r).word === "Unresolved" && !closed.has(r.id) && r.id !== shown).map((r) => (
    <Notice key={r.id} tone="fail" title={`${unresolvedLine(r)}.`} onClose={() => setClosed(new Set([...closed, r.id]))}>
      <p className="text-fg-muted">Reconcile it, or close it in the Binance app.{" "}
        <TextButton size="inline" className="text-primary!" onClick={() => { showLiveRun(r.id); showToolWindow("inspector", "right"); }}>Open Recovery</TextButton>
      </p>
    </Notice>
  ));
}
