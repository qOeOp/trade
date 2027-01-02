// Why a Paper start, stop, resume or delete would be refused on one computer now: the operation that holds its lock, its
// free room and its version. state/paper.ts gives them what the page knows.
import { runKey, runName, type Listing, type PaperRun } from "../lib/paperApi";
import { placeOf, type Place } from "../lib/place";

/** The page's starts (by lib/place.ts placed), stops and resumes (by runKey) in flight. */
export type InFlight = { starts: ReadonlyMap<string, number>; stops: ReadonlySet<string>; resumes: ReadonlySet<string> };

/** Whether `run` is being stopped: a stop in `asked`, not yet answered, or one the listing shows. */
export const isStopping = (run: PaperRun, asked: ReadonlySet<string>) => asked.has(runKey(run)) || run.state === "stopping";

/** Which other Paper operation holds the lock `action` (Start, Resume or Delete) needs on the computer `place`, as its
 *  listing last said and this page's starts, stops and resumes in flight, and when `action` opens again; or null. There are
 *  two (paper/recovery.py): one every stop, resume, delete and seal takes, and a start as it is admitted; another a start
 *  alone holds from its preparation on, which takes minutes, so another version's start holds up only a start. An operation
 *  meanwhile waits and is refused PAPER_LIFECYCLE_BUSY. `own` is what the action is for and its own button already shows: a
 *  version's start, or a run (runKey). A run ended and not yet sealed or resumed by the daemon counts (paper/serve.py tick),
 *  unless its recovery was refused: that is retried only briefly each tick and waits on the user. */
export function lifecycleBusy(listing: Listing | null, action: string, own: { candidate?: string; run?: string },
                              { starts, stops, resumes }: InFlight, place: Place): string | null {
  const mine = [...starts.keys()].map(placeOf).filter((s) => s.machine === place).map((s) => s.id);
  const other = [...listing?.starting ?? [], ...mine].find((c) => c !== own.candidate);
  if (other && action === "Start") return `${other} is being started; ${action} opens once it runs`;
  const run = listing?.runs.find((r) => runKey(r) !== own.run && (isStopping(r, stops) || resumes.has(runKey(r)) || (r.state === "ended" && !r.recovery)));
  if (!run) return null;
  const name = `Paper ${runName(run)} · ${run.candidate ?? "no candidate"}`;
  return isStopping(run, stops) ? `${name} is stopping and sealing; ${action} opens once it is sealed`
    : resumes.has(runKey(run)) ? `${name} is resuming; ${action} opens once it runs`
    : `${name} has ended and is being sealed or resumed; ${action} opens once it is`;
}

/** Why a start of `candidate` at `place` now could only be refused: that daemon does not take what this computer prepares,
 *  another run does not fit its paper memory, as its admission refuses it (paper/runs.py memory_state), or another lifecycle
 *  operation holds its lock; or null. */
export function startBlocked(listing: Listing | null, candidate: string, now: InFlight, place: Place, own: Listing | null): string | null {
  if (place !== null && listing && (!listing.start || !own?.start || listing.start.format !== own.start.format))
    return `${place} runs ${listing.start ? `version ${listing.start.version}` : "an earlier version"}, which does not take a start from this computer: release the same version there`;
  return listing?.memory?.full ? `No room for another paper run${place ? ` on ${place}` : ""}: ${listing.memory.full}` : lifecycleBusy(listing, "Start", { candidate }, now, place);
}
