import { useEffect, useState } from "react";
import { RoleMark } from "../../icons/marks";
import { useAtom } from "../../state/atom";
import { ACTIVE } from "../../model/chain";
import type { ResearchLine } from "../../lib/lines";
import { startDialog, starting, usePaperRuns } from "../../state/paper";
import { followReadings, useLineReadings } from "../../state/researchReadings";
import { useResearchLines } from "../../state/researchLines";
import { Sheet } from "../../ui/Sheet";
import { Skeleton } from "../../ui/Missing";
import { PhoneRow } from "../../ui/PhoneParts";
import { Version } from "./RunCards";

/** Versions shown of a line before its `Older versions` row. */
const SHOWN = 6;

/** The versions that cannot start now, each with why: a run of it not sealed yet, or a start of it in flight from
 *  this page or another (the daemon refuses a second run of a version either way). */
export function usePaperBusy(): ReadonlyMap<string, string> {
  const listing = usePaperRuns(), own = useAtom(starting);
  const busy = new Map<string, string>();
  for (const r of listing?.runs ?? []) if (r.candidate && ACTIVE.has(r.state)) busy.set(r.candidate, "Running");
  for (const c of [...own.keys(), ...(listing?.starting ?? [])]) busy.set(c, "Starting");
  return busy;
}

/** A line's versions in the order a phone offers them: its recommended one first, then the newest first. */
export const offered = (line: ResearchLine, recommended: string | null | undefined) => {
  const newest = [...line.candidates].reverse();
  return recommended && newest.includes(recommended) ? [recommended, ...newest.filter((c) => c !== recommended)] : newest;
};

function LineVersions({ line, recommended, busy, pick }: { line: ResearchLine; recommended: string | null | undefined; busy: ReadonlyMap<string, string>; pick: (v: string) => void }) {
  const [all, setAll] = useState(false);
  const versions = offered(line, recommended), shown = all ? versions : versions.slice(0, SHOWN), older = versions.length - shown.length;
  return (
    <section>
      <h3 className="truncate px-4 pb-1 pt-3 font-mono text-small text-fg-faint">{line.name}</h3>
      <div className="divide-y divide-line-strong border-y border-line-strong">
        {shown.map((v) => {
          const why = busy.get(v);
          return (
            <PhoneRow key={v} disabled={why !== undefined} onClick={() => pick(v)}>
              <span className="grid w-3.5 shrink-0 place-items-center">{v === recommended && <RoleMark role="recommended" />}</span>
              <span className={`flex min-w-0 flex-1 ${why ? "opacity-50" : ""}`}><Version name={v} /></span>
              <span className="shrink-0 text-fg-faint">{why ?? (v === recommended ? "Recommended" : "")}</span>
            </PhoneRow>
          );
        })}
        {older > 0 && <PhoneRow onClick={() => setAll(true)}>
          <span className="w-3.5 shrink-0" /><span className="flex-1 text-link">Older versions</span><span className="shrink-0 tabular-nums text-fg-faint">{older}</span>
        </PhoneRow>}
      </div>
    </section>
  );
}

/** What Run paper… opens on a phone: each open line's versions to pick one from; the pick opens the desktop's Run
 *  paper dialog, which asks the contracts before anything starts. A version that cannot start now is shown, not offered. */
export function RunPaperSheet({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { lines, loaded, error } = useResearchLines(), { lines: readings } = useLineReadings(), busy = usePaperBusy();
  useEffect(() => { if (!open) return; followReadings(true); return () => followReadings(false); }, [open]);
  const shown = [...lines].reverse().filter((l) => !l.closed && l.candidates.length);
  const pick = (version: string) => { onClose(); startDialog.set(version); };
  return (
    <Sheet open={open} onClose={onClose} title="Run paper">
      <div className="pb-4 text-dense">
        <h2 className="px-4 text-h2 font-semibold">Run paper</h2>
        {shown.map((l) => <LineVersions key={l.name} line={l} recommended={readings[l.name]?.recommended} busy={busy} pick={pick} />)}
        {!loaded && error && <p className="px-4 pt-3 text-fg-faint">{error}</p>}
        {!loaded && !error && <div className="mt-3 divide-y divide-line-strong border-y border-line-strong">
          {[0, 1, 2].map((i) => <div key={i} className="flex min-h-11 items-center gap-2 px-4"><span className="w-3.5 shrink-0" /><Skeleton className="w-48" /></div>)}
        </div>}
        {loaded && !shown.length && <p className="px-4 pt-3 text-fg-faint">No open research line has a version.</p>}
      </div>
    </Sheet>
  );
}
