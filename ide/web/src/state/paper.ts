// Paper runs on the page: whether the page's server has a paper daemon and reaches it, the runs it lists
// (read every few seconds while it does and the page shows), starts and stops in flight, the dialogs that ask before one,
// the last notice for the status bar and the last refused action. The run the Runs page shows is state/shown.ts's.
import { ApiError, NoAnswer, errorText } from "../lib/transport";
import { paperApi, type Listing, type PaperRun } from "../lib/paperApi";
import { shared } from "../lib/shared";
import { polled } from "../lib/polled";
import { presence, type Presence } from "../lib/presence";
import { ACTIVE } from "../model/chain";
import { atom, useAtom } from "./atom";
import { openRun, phoneNow } from "./phone";
import { showRunsPage } from "./shell";
import { chooseRun, pickWanted } from "./stage";
import { confirmStart, pendingStart, unconfirmedStarts, unsettled, type PendingStart, type Scope } from "../lib/pendingStarts";
import { sessionRequired } from "./session";

const POLL_MS = 3000, PHONE_POLL_MS = 15_000;
// A failure stays longer: a start can fail minutes after its click, when nobody watches the bar.
const NOTICE_MS = 6000, FAILED_MS = 30_000;

/** Whether the page's server has a paper daemon (`--paper`, lib/presence.ts); "offline" also while it cannot read its
 *  runs (its database or Docker not answering), asked again every few seconds, so the Runs page says the daemon is down
 *  instead of vanishing. */
export const paperService = atom<Presence>("checking");
export const paperRuns = atom<Listing | null>(null);
/** Versions being started from this page, each with when its start was asked (ms): the server answers only
 *  once it has the runtime image (a pull when the host lacks it) and the run's containers are up. */
export const starting = atom<ReadonlyMap<string, number>>(new Map());
export const stopping = atom<ReadonlySet<number>>(new Set());
export const resuming = atom<ReadonlySet<number>>(new Set());
export const deleting = atom<ReadonlySet<number>>(new Set());
/** "Run paper" open for a version; "Stop paper?" or "Delete run?" open for a run. */
export const startDialog = atom<string | null>(null);
export const stopDialog = atom<PaperRun | null>(null);
export const deleteDialog = atom<PaperRun | null>(null);
export const notice = atom<{ text: string; failed: boolean; n: number } | null>(null);
/** The last refused start, stop, resume or delete, shown over the page until it is closed or another
 *  replaces it: a refusal can come seconds after its click, and the phone has no status bar. */
export const refusal = atom<{ title: string; code: string; message: string; next: string[] } | null>(null);

export const usePaperService = () => useAtom(paperService);
/** The page has a paper daemon behind it: its server has a daemon, answering or not. */
export const usePaperPanel = () => { const service = useAtom(paperService); return service === "present" || service === "offline"; };
export const usePaperRuns = () => useAtom(paperRuns);
/** Whether `candidate` is being started: from this page (`own`), or from another page or device as the daemon's
 *  listing says, which refuses a second start meanwhile. */
export const isStarting = (candidate: string, own: ReadonlyMap<string, number> = starting.get(), listing: Listing | null = paperRuns.get()) =>
  own.has(candidate) || (listing?.starting.includes(candidate) ?? false);
export const useStarting = (candidate: string) => isStarting(candidate, useAtom(starting), usePaperRuns());

let shown = 0;
function say(text: string, failed = false): void {
  const n = ++shown;
  notice.set({ text, failed, n });
  window.setTimeout(() => { if (notice.get()?.n === n) notice.set(null); }, failed ? FAILED_MS : NOTICE_MS);
}
function refuse(title: string, error: unknown): void {
  if (error instanceof ApiError && error.code === "AUTH_REQUIRED") sessionRequired.set(true);
  refusal.set(error instanceof ApiError ? { title, code: error.code, message: error.message, next: error.next }
    : { title, code: "PAPER_FAILED", message: String(error), next: [] });
}
const add = <T,>(set: ReadonlySet<T>, item: T) => new Set([...set, item]);
const drop = <T,>(set: ReadonlySet<T>, item: T) => new Set([...set].filter((x) => x !== item));

// Polls the daemon goes unanswered before the page calls it offline: one may be a blip.
const MISSES = 2;
let missed = 0;
/** A listing refused for these is a miss: the daemon is not answering, or cannot reach its database or Docker, so
 *  its last listing is no longer current (the page calls it offline and keeps it as the last facts). */
const MISSING = new Set(["PAPER_UNAVAILABLE", "LEDGER_UNAVAILABLE", "RUNTIME_UNAVAILABLE"]);

/** Reads the daemon's runs; false on a miss. A daemon not yet "present" turns offline on its first miss; only poll()
 *  makes it present, after asking for the starts this tab left unanswered. */
async function refreshRuns(): Promise<boolean> {
  try {
    const listing = await paperApi<Listing>("/runs");
    // A response can be lost while the server succeeds. Polling acknowledges that
    // original operation too, so a later explicit Run again is a new user command.
    for (const run of listing.runs) if (run.op_id) confirmStart(run.op_id);
    missed = 0;
    paperRuns.set(shared(paperRuns.get(), listing));
    if (!phoneNow() && pickWanted(listing.runs)) showRunsPage();
    return true;
  } catch (error) {
    if (error instanceof ApiError && error.code === "AUTH_REQUIRED") sessionRequired.set(true);
    if (error instanceof ApiError && MISSING.has(error.code)) {
      if (++missed >= MISSES || paperService.get() !== "present") paperService.set("offline");
      return false;
    }
    say(`Paper runs could not be read: ${errorText(error)}`, true);
    return true;
  }
}

async function poll(): Promise<void> {
  if (paperService.get() === "present") return void await refreshRuns();
  try {
    await paperApi("/health");
  } catch (error) {
    if (error instanceof ApiError && error.code === "AUTH_REQUIRED") sessionRequired.set(true);
    const status = error instanceof NoAnswer ? null : error instanceof ApiError && error.code === "NOT_FOUND" ? 404 : 0;
    return void paperService.set(presence(paperService.get(), status, false));
  }
  if (!await refreshRuns()) return;
  paperService.set("present");
  // Each time the daemon answers again (at load, or back from offline): the starts whose answer was lost,
  // except those this page is sending now.
  await Promise.all(unconfirmedStarts().filter((p) => !starting.get().has(p.candidate)).map(checkStart));
}

/** With a daemon behind the page's server, follows it: its runs while it answers, its health while not. */
export async function detectPaperService(): Promise<void> {
  await polled(poll, () => paperService.get() === "absent" ? null : phoneNow() ? PHONE_POLL_MS : POLL_MS).read();
}

async function checkStart(p: PendingStart): Promise<void> { // an unanswered start, never resent
  const prior = await paperApi<{ run: unknown }>(`/starts?op_id=${encodeURIComponent(p.op_id)}`).catch(() => null);
  if (prior?.run) confirmStart(p.op_id);
  else if (prior && paperRuns.get()?.starting.includes(p.candidate) === false) {
    // No record of it and the version is not starting: it never reached the daemon, or failed before it was recorded,
    // and no run will come of it. Said once, and the command dropped: a click again is a new start. While the version
    // is still starting, it is asked again later.
    confirmStart(p.op_id);
    say(`Paper start not confirmed · ${p.candidate} · no run was recorded; start it again`, true);
  }
}
/** The version's run that has not been sealed yet, if any (one per version at a time). */
export const activeRun = (listing: Listing | null, candidate: string) =>
  listing?.runs.find((r) => r.candidate === candidate && ACTIVE.has(r.state));

/** Which other Paper lifecycle operation holds the one lock every start, stop, resume and delete takes
 *  (paper/recovery.py), as the listing last said and this page's starts, stops and resumes in flight, and when
 *  `action` (Start, Resume or Delete) opens again; or null. An operation meanwhile waits and is refused
 *  PAPER_LIFECYCLE_BUSY. `own` is what the action is for and its own button already shows: a version's start, or a
 *  run. A run ended and not yet sealed or resumed by the daemon counts (paper/serve.py tick), unless its recovery was
 *  refused: that is retried only briefly each tick and waits on the user. */
export function lifecycleBusy(listing: Listing | null, action: string, own: { candidate?: string; run?: number },
                              { starts, stops, resumes }: Held = held()): string | null {
  const other = [...listing?.starting ?? [], ...starts.keys()].find((c) => c !== own.candidate);
  if (other) return `${other} is being started; ${action} opens once it runs`;
  const run = listing?.runs.find((r) => r.paper_id !== own.run && (isStopping(r, stops) || resumes.has(r.paper_id) || (r.state === "ended" && !r.recovery)));
  if (!run) return null;
  const name = `Paper run ${run.paper_id} · ${run.candidate ?? "no candidate"}`;
  return isStopping(run, stops) ? `${name} is stopping and sealing; ${action} opens once it is sealed`
    : resumes.has(run.paper_id) ? `${name} is resuming; ${action} opens once it runs`
    : `${name} has ended and is being sealed or resumed; ${action} opens once it is`;
}

/** Why a start of `candidate` now could only be refused: another run does not fit the paper memory, as the server's
 *  admission refuses it (paper/runs.py memory_state), or another lifecycle operation holds the lock; or null. */
export const startBlocked = (listing: Listing | null, candidate: string, now: Held = held()) =>
  listing?.memory?.full ? `No room for another paper run: ${listing.memory.full}` : lifecycleBusy(listing, "Start", { candidate }, now);
/** This page's starts, stops and resumes in flight: as they stand, or read in a render so that it follows them. */
type Held = { starts: ReadonlyMap<string, number>; stops: ReadonlySet<number>; resumes: ReadonlySet<number> };
const held = (): Held => ({ starts: starting.get(), stops: stopping.get(), resumes: resuming.get() });
const useHeld = (): Held => ({ starts: useAtom(starting), stops: useAtom(stopping), resumes: useAtom(resuming) });
export const useLifecycleBusy = (action: string, own: { candidate?: string; run?: number }) => lifecycleBusy(usePaperRuns(), action, own, useHeld());
export const useStartBlocked = (candidate: string) => startBlocked(usePaperRuns(), candidate, useHeld());

/** Starts a run of `candidate`: with the contracts of its last research replay, or the ones given; the
 *  Runs page then shows it, or on a phone the run's page. */
export async function startPaper(candidate: string, scope: Scope = {}): Promise<boolean> {
  if (starting.get().has(candidate)) return false;
  if (isStarting(candidate)) {  // from another page or device: the daemon would refuse it the same way
    refuse(`Paper run not started · ${candidate}`, new ApiError("PAPER_RUN_ACTIVE", `${candidate} is already starting`));
    return false;
  }
  starting.set(new Map([...starting.get(), [candidate, Date.now()]]));
  const pending = pendingStart(candidate, scope);
  try {
    type Started = { paper_id: number; symbols: string[] };
    const prior = await paperApi<{ run: Started | null }>(`/starts?op_id=${encodeURIComponent(pending.op_id)}`);
    // A start this page asked for before may have been accepted already; a new one is not sent while it could only be refused.
    const listing = paperRuns.get(), limit = prior.run ? null : startBlocked(listing, candidate);
    if (limit) throw new ApiError(listing?.memory?.full ? "PAPER_MEMORY_FULL" : "PAPER_LIFECYCLE_BUSY", `${limit}. Then start this again.`);
    const run = prior.run ?? await paperApi<Started>("/runs", { method: "POST", body: { candidate, ...scope, op_id: pending.op_id } });
    confirmStart(pending.op_id);
    const listed = run.symbols.length > 4 ? `${run.symbols.slice(0, 3).join(", ")} and ${run.symbols.length - 3} more` : run.symbols.join(", ");
    say(`Paper start accepted · ${candidate} · ${listed} · checking server status`);
    await refreshRuns();
    if (phoneNow()) openRun({ kind: "paper", id: run.paper_id });
    else {
      const started = paperRuns.get()?.runs.find((r) => r.paper_id === run.paper_id);
      if (started) chooseRun(started);
      showRunsPage();
    }
    return true;
  } catch (error) {
    if (error instanceof ApiError && !unsettled(error.code)) confirmStart(pending.op_id);
    if (error instanceof ApiError && error.code === "NO_LAST_REPLAY") startDialog.set(candidate);
    else refuse(`Paper run not started · ${candidate}`, error);
    return false;
  } finally {
    starting.set(new Map([...starting.get()].filter(([c]) => c !== candidate)));
  }
}

/** Asks the server for `action` on `run`, which `busy` holds meanwhile, says `done` of its answer, then reads the
 *  listing again. */
async function act(busy: typeof stopping, run: PaperRun, action: string, done: (state?: string) => string,
                   failed: string): Promise<void> {
  busy.set(add(busy.get(), run.paper_id));
  try {
    const answer = await paperApi<{ state?: string }>(`/runs/${run.paper_id}/${action}`, { method: "POST", body: {} });
    say(done(answer?.state));
    await refreshRuns();
  } catch (error) {
    refuse(failed, error);
  } finally {
    busy.set(drop(busy.get(), run.paper_id));
  }
}

/** Whether `run` is being stopped: a stop asked from this page and not yet answered, or one the listing shows. */
export const isStopping = (run: PaperRun, asked: ReadonlySet<number> = stopping.get()) => asked.has(run.paper_id) || run.state === "stopping";
export const useStopping = (run: PaperRun | undefined) => { const asked = useAtom(stopping); return run !== undefined && isStopping(run, asked); };

/** Stops and seals; open positions remain an at-stop observation, not a closing fill. A run already being
 *  stopped is not asked again. */
export const stopPaper = async (run: PaperRun): Promise<void> => isStopping(run) ? undefined : act(stopping, run, "stop",
  (state) => state === "sealed" ? `Paper run already sealed · ${run.candidate ?? run.paper_id}`
    : `Paper stopping · ${run.candidate ?? run.paper_id} · its orders are cancelled, then it is sealed`,
  `Paper run not stopped · ${run.candidate ?? run.paper_id}`);

/** Continue this exact unsealed run; the server validates its native recovery originals. */
export const resumePaper = async (run: PaperRun): Promise<void> => resuming.get().has(run.paper_id) ? undefined
  : act(resuming, run, "resume", () => `Resume requested · run ${run.paper_id} · waiting for server status`,
    `Paper run not resumed · run ${run.paper_id}`);

/** Deletes a sealed run from the Paper database (Dolt history and its backup keep it); the Paper database never
 *  reaches the research ledger or its public copy. */
export const deletePaper = async (run: PaperRun): Promise<void> => deleting.get().has(run.paper_id) ? undefined
  : act(deleting, run, "delete", () => `Paper run deleted · ${run.candidate ?? run.paper_id} · run ${run.paper_id}`,
    `Paper run not deleted · ${run.candidate ?? run.paper_id}`);

/** What a page start of a version takes: its last research replay's contracts the current month's universe holds
 *  and Binance trades (null when it has no replay), the replay's others (`outside` that month, `stopped` at Binance; a
 *  start is refused either), and the account every
 *  page start runs with, as the controller states it. */
export type StartDefaults = { symbols: string[] | null; outside: string[]; stopped: string[]; account: { starting_balance_usdt: string; leverage: string } };
export async function startDefaults(candidate: string): Promise<StartDefaults> {
  const found = await paperApi<{ last: { symbols: string[]; outside: string[]; not_trading: Record<string, string> | null } | null; account: StartDefaults["account"] }>(`/defaults?candidate=${encodeURIComponent(candidate)}`);
  return { symbols: found.last?.symbols ?? null, outside: found.last?.outside ?? [], stopped: Object.keys(found.last?.not_trading ?? {}), account: found.account };
}
