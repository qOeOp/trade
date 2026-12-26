// Which versions a version picker (a phone's Run paper, the release host's toolbar) shows as unable to start now.
import { ACTIVE } from "../model/chain";
import { useAtom } from "./atom";
import { placeOf } from "../lib/place";
import { useMachines } from "./machines";
import { starting, usePaperRuns } from "./paper";

/** The versions that cannot start now, each with why: a run of it not sealed yet (one computer refuses a second run of a
 *  version; with a remote machine registered it can still start on another), or a start of it in flight from this page
 *  or another. */
export function usePaperBusy(): ReadonlyMap<string, string> {
  const listing = usePaperRuns(), own = useAtom(starting), machines = useMachines();
  const busy = new Map<string, string>();
  if (!machines.length) for (const r of listing?.runs ?? []) if (r.candidate && ACTIVE.has(r.state)) busy.set(r.candidate, "Running");
  for (const c of [...[...own.keys()].map((key) => placeOf(key).id), ...(listing?.starting ?? [])]) busy.set(c, "Starting");
  return busy;
}
