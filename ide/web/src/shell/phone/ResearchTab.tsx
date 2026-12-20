import { useState } from "react";
import { PhonePage } from "../../ui/PhoneBar";
import { PhoneDisclosure } from "../../ui/PhoneParts";
import { ReadingBadge } from "../../widgets/ReadingBadge";
import { Skeleton, SkeletonLines } from "../../ui/Missing";
import { pct } from "../../lib/format";
import type { ResearchLine } from "../../lib/lines";
import { useLineReadings, type LineReading } from "../../state/researchReadings";
import { useResearchLines } from "../../state/researchLines";
import { TextButton } from "../../ui/TextButton";
import { startDialog, usePaperService } from "../../state/paper";
import { usePaperBusy } from "../../state/paperBusy";
import { PhoneTop } from "./PhoneTop";

/** What a line recommends, opened in its row: the version and how long the recommendation has stood; or that its latest research run is no
 *  longer eligible (CF-08). The two numbers themselves are the row's badge, which stays in sight; a badge without an
 *  annual return holds no drawdown either, so the drawdown stays here then. An open line's recommended version has
 *  Run paper… at the end of its row. */
function Opened({ line, r, read }: { line: ResearchLine; r: LineReading | null | undefined; read: boolean }) {
  const paper = usePaperService() === "present", busy = usePaperBusy();
  const tail = <>{line.closed ? "closed" : "open"} · development {line.dev_start} to {line.dev_end}</>;
  if (r === undefined) return read ? <p className="text-dense text-fg-faint">Not in the last reading</p> : <SkeletonLines />;
  if (r === null) return <p className="text-dense text-fg-muted">{line.closed ? "No recommendation" : "No recommendation yet"} · {tail}</p>;
  const dd = r.max_drawdown, annual = r.annual_return;
  return (
    <div className="space-y-2 text-dense">
      <p className="flex min-w-0 items-center gap-2"><span className="shrink-0 text-fg-faint">Recommended</span><span className="truncate font-mono">{r.recommended}</span>
        {r.eligible === false && <span className="shrink-0 text-misses-fg">Ineligible now</span>}
        {paper && !line.closed && <span className="ml-auto shrink-0">{busy.has(r.recommended) ? <span className="text-fg-faint">{busy.get(r.recommended)}</span>
          : <TextButton size="form" className="-mr-1" onClick={() => startDialog.set(r.recommended)}>Run paper…</TextButton>}</span>}</p>
      {r.eligible === false && <p className="text-fg-muted">Its latest research run{r.trial_id ? ` (trial ${r.trial_id})` : ""} no longer carries economic evidence.</p>}
      {annual === null && dd !== null && <p className="flex justify-between tabular-nums"><span>Max drawdown</span><span>{pct(dd)}</span></p>}
      <p className="text-fg-muted">{r.runs_since ? `Unchanged for the last ${r.runs_since} of ${r.research_runs} research runs` : `Changed at the latest of ${r.research_runs} research runs`} · {tail}</p>
    </div>
  );
}

/** The Research tab: every line, open ones first and the newest first, each its recommendation read from the ledger as
 *  the desktop's badge, opening in place. The graph, versions and sources are the desktop's. */
export function ResearchTab() {
  const { lines, loaded, error } = useResearchLines(), { lines: readings, read } = useLineReadings();
  const asked = new URLSearchParams(window.location.search).get("line"), [open, setOpen] = useState<string | null>(asked);
  const order = [...lines].reverse().sort((a, b) => Number(a.closed) - Number(b.closed)), closed = lines.filter((l) => l.closed).length;
  return (
    <>
      <PhoneTop title="Research" aside={loaded ? `${lines.length - closed} open · ${closed} closed` : undefined} line={open} />
      <PhonePage>
        {!loaded && error && <p className="p-4 text-dense text-fg-faint">{error}</p>}
        <p className="flex justify-between border-b border-line px-3 py-1.5 text-small text-fg-faint"><span>Annual | max drawdown, recommended</span><span>Versions</span></p>
        {!loaded && !error && [0, 1, 2, 3].map((i) => (
          <div key={i} className="flex items-center gap-2 border-b border-line px-3 py-2">
            <ReadingBadge reading={null} busy />
            <Skeleton className="w-36" /><span className="ml-auto"><Skeleton className="w-6" /></span>
          </div>
        ))}
        {order.map((line) => {
          const r = readings[line.name];
          return (
            <PhoneDisclosure key={line.name} open={open === line.name} onToggle={() => setOpen(open === line.name ? null : line.name)}
              head={<><ReadingBadge reading={r && r.eligible !== false ? r : null} busy={!read && r === undefined}
                                    status={r?.eligible === false ? "Ineligible" : r === null ? "None" : undefined} />
                <span className={`min-w-0 flex-1 truncate font-mono text-dense ${line.closed ? "text-fg-muted" : ""}`}>{line.name}</span>
                <span className="shrink-0 text-dense tabular-nums text-fg-faint">{line.candidates.length}</span></>}>
              <Opened line={line} r={r} read={read} />
            </PhoneDisclosure>
          );
        })}
      </PhonePage>
    </>
  );
}
