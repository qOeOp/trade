import { TextButton } from "../../ui/TextButton";
import { paperAction } from "../../model/liveLaunchRows";
import type { LivePaperRead } from "../../model/liveTrading";
import type { PaperRun } from "../../lib/paperApi";
import { startPaper, usePaperService, useStarting } from "../../state/paper";
import { chooseRun } from "../../state/stage";
import { showRunsPage } from "../../state/shell";

/** The Paper reconciliation row's action (model/liveLaunchRows.ts paperAction): open this version's unsealed Paper run, or
 *  start one on the contracts typed here through the Paper service, as the Runs page would; nothing once it reconciles. */
export function LivePaperAction({ candidate, symbols, paper, unsealed }: {
  candidate: string | null; symbols: string[] | null; paper: LivePaperRead | null; unsealed: PaperRun | null;
}) {
  const service = usePaperService(), pending = useStarting(candidate ?? "");
  const action = candidate && symbols ? paperAction(paper, unsealed && { paperId: unsealed.paper_id, same: true }) : null;
  if (!action || !candidate || !symbols) return null;
  if (action === "open" && unsealed) return <TextButton size="form" onClick={() => { chooseRun(unsealed); showRunsPage(); }}>Open Paper run {unsealed.paper_id}</TextButton>;
  const absent = service !== "present", why = service === "absent" ? "Paper runs are not served by this IDE." : service === "offline" ? "The Paper service is not answering." : null;
  return <>
    <TextButton size="form" disabled={absent || pending} onClick={() => void startPaper(candidate, { symbols })}>
      {pending ? "Starting in Paper…" : "Run in Paper on these contracts"}</TextButton>
    {why && <span className="self-center text-small text-fg-faint">{why}</span>}
  </>;
}
