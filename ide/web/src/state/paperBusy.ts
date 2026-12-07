// Which versions a version picker (a phone's Run paper, the release host's toolbar) shows as unable to start now.
import { ACTIVE } from "../model/chain";
import { useAtom } from "./atom";
import { starting, usePaperRuns } from "./paper";

/** The versions that cannot start now, each with why: a run of it not sealed yet, or a start of it in flight from
 *  this page or another (the daemon refuses a second run of a version either way). */
export function usePaperBusy(): ReadonlyMap<string, string> {
  const listing = usePaperRuns(), own = useAtom(starting);
  const busy = new Map<string, string>();
  for (const r of listing?.runs ?? []) if (r.candidate && ACTIVE.has(r.state)) busy.set(r.candidate, "Running");
  for (const c of [...own.keys(), ...(listing?.starting ?? [])]) busy.set(c, "Starting");
  return busy;
}
