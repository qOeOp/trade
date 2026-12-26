// What the page asks of a Paper run it lists: stop and seal, resume, delete, each of the daemon that has the run
// (lib/paperApi.ts runApi). A start is state/paper.ts's.
import { runApi, runKey, runName, type PaperRun } from "../lib/paperApi";
import { deleting, isStopping, refresh, refuse, resuming, say, stopping } from "./paper";

const add = <T,>(set: ReadonlySet<T>, item: T) => new Set([...set, item]);
const drop = <T,>(set: ReadonlySet<T>, item: T) => new Set([...set].filter((x) => x !== item));

/** Asks the daemon that has `run` for `action`, which `busy` holds meanwhile, says `done` of its answer, then reads that
 *  daemon's listing again. */
async function act(busy: typeof stopping, run: PaperRun, action: string, done: (state?: string) => string,
                   failed: string): Promise<void> {
  const key = runKey(run);
  busy.set(add(busy.get(), key));
  try {
    const answer = await runApi<{ state?: string }>(key, `/${action}`, { method: "POST", body: {} });
    say(done(answer?.state));
    await refresh(run.machine);
  } catch (error) {
    refuse(failed, error);
  } finally {
    busy.set(drop(busy.get(), key));
  }
}

const titled = (run: PaperRun) => `${run.candidate ?? run.paper_id}${run.machine ? ` on ${run.machine}` : ""}`;

/** Stops and seals; open positions remain an at-stop observation, not a closing fill. A run already being
 *  stopped is not asked again. */
export const stopPaper = async (run: PaperRun): Promise<void> => isStopping(run) ? undefined : act(stopping, run, "stop",
  (state) => state === "sealed" ? `Paper run already sealed · ${titled(run)}`
    : `Paper stopping · ${titled(run)} · its orders are cancelled, then it is sealed`,
  `Paper run not stopped · ${titled(run)}`);

/** Continue this exact unsealed run; the server validates its native recovery originals. */
export const resumePaper = async (run: PaperRun): Promise<void> => resuming.get().has(runKey(run)) ? undefined
  : act(resuming, run, "resume", () => `Resume requested · ${runName(run)} · waiting for server status`,
    `Paper run not resumed · ${runName(run)}`);

/** Deletes a sealed run from the Paper database (Dolt history and its backup keep it); the Paper database never
 *  reaches the research ledger or its public copy. */
export const deletePaper = async (run: PaperRun): Promise<void> => deleting.get().has(runKey(run)) ? undefined
  : act(deleting, run, "delete", () => `Paper run deleted · ${run.candidate ?? run.paper_id} · ${runName(run)}`,
    `Paper run not deleted · ${titled(run)}`);
