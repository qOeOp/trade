// Paper runs on the page: whether the page's server has a paper daemon and reaches it, the runs it lists
// (read every few seconds while it does and the page shows) with those of the remote machines (machines.ts), starts and stops in flight, the dialogs that ask before one,
// the last notice for the status bar and the last refused action. The run the Runs page shows is state/shown.ts's.
import { ApiError, NoAnswer, errorText } from "../lib/transport";
import { paperApi, runKey, runName, viaHere, type Listing, type PaperRun } from "../lib/paperApi";
import { placed, placeName, placeOf, type Place } from "../lib/place";
import { shared } from "../lib/shared";
import { polled } from "../lib/polled";
import { presence, type Presence } from "../lib/presence";
import { ACTIVE } from "../model/chain";
import { atom, useAtom } from "./atom";
import { machineOf, machineRuns, machines, readMachine, useMachines, type Machine } from "./machines";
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
/** What this computer's daemon last listed. */
const here = atom<Listing | null>(null);
/** Every Paper run the page lists, on this computer and on each remote machine; its memory is this computer's. Null
 *  until a daemon has listed its runs. */
export const paperRuns = atom<Listing | null>(null);
/** Versions being started from this page, by where (lib/place.ts placed: `ema@2`, `box/ema@2`), each with when its start was asked (ms): the server answers only
 *  once it has the runtime image (a pull when the host lacks it) and the run's containers are up. */
export const starting = atom<ReadonlyMap<string, number>>(new Map());
/** Runs (runKey) whose stop, resume or delete this page asked for and has no answer to yet. */
export const stopping = atom<ReadonlySet<string>>(new Set());
export const resuming = atom<ReadonlySet<string>>(new Set());
export const deleting = atom<ReadonlySet<string>>(new Set());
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
/** Whether the daemon that has `run` answers: this computer's, or its machine's. */
export const runService = (run: PaperRun | null, service: Presence): Presence => (run?.machine ? run.unread === undefined ? "present" : "offline" : service);
export const useRunService = (run: PaperRun | null) => runService(run, usePaperService());

const others = (listing: Listing | null, place: string) => (listing?.sending ?? []).filter((s) => s.machine === place).map((s) => s.candidate);
/** What the daemon of `place` last listed; a machine's starts include the ones this computer is sending it. */
export function listingAt(place: Place, own: Listing | null = here.get(), all: readonly Machine[] = machines.get() ?? []): Listing | null {
  if (place === null) return own;
  const machine = all.find((m) => m.name === place), value = machine?.paper.value;
  return machine && value ? { ...value, runs: machineRuns(machine), starting: [...value.starting, ...others(own, place)] } : null;
}
export const useListingAt = (place: Place) => listingAt(place, useAtom(here), useMachines());

/** Puts the machines' runs beside this computer's. A listed run settles the start this tab asked for. */
function merge(): void {
  const own = here.get(), all = machines.get() ?? [], runs = [...own?.runs ?? [], ...all.flatMap(machineRuns)];
  for (const run of runs) if (run.op_id) confirmStart(run.op_id);
  if (!own && !all.some((m) => m.paper.value)) return;
  const answering = all.filter((m) => m.paper.value && !m.paper.error);
  paperRuns.set(shared(paperRuns.get(), {
    ...own ?? { memory: null, starting: [] }, runs,
    running: (own?.running ?? 0) + answering.reduce((n, m) => n + m.paper.value!.running, 0),
    starting: [...own?.starting ?? [], ...(own?.sending ?? []).map((s) => s.candidate), ...answering.flatMap((m) => m.paper.value!.starting)],
  }));
  if (!phoneNow() && pickWanted(runs)) showRunsPage();
}
here.subscribe(merge);
machines.subscribe(() => { merge(); void askAgain(); });

/** Whether `candidate` is being started: from this page (`own`), or from another page or device as the daemon's
 *  listing says, which refuses a second start meanwhile. At `place` alone, or anywhere when none is given. */
export const isStarting = (candidate: string, own: ReadonlyMap<string, number> = starting.get(), listing: Listing | null = paperRuns.get(), place?: Place) =>
  [...own.keys()].some((key) => { const at = placeOf(key); return at.id === candidate && (place === undefined || at.machine === place); })
  || (listing?.starting.includes(candidate) ?? false);
export function useStarting(candidate: string, place?: Place): boolean {
  const own = useAtom(starting), every = usePaperRuns(), one = useListingAt(place ?? null);
  return isStarting(candidate, own, place === undefined ? every : one, place);
}

let shown = 0;
export function say(text: string, failed = false): void {
  const n = ++shown;
  notice.set({ text, failed, n });
  window.setTimeout(() => { if (notice.get()?.n === n) notice.set(null); }, failed ? FAILED_MS : NOTICE_MS);
}
export function refuse(title: string, error: unknown): void {
  if (error instanceof ApiError && error.code === "AUTH_REQUIRED") sessionRequired.set(true);
  refusal.set(error instanceof ApiError ? { title, code: error.code, message: error.message, next: error.next }
    : { title, code: "PAPER_FAILED", message: String(error), next: [] });
}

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
    missed = 0;
    here.set(shared(here.get(), listing));  // merge() lists it, and settles a start whose response was lost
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
  await Promise.all(unconfirmedStarts().filter((p) => !p.machine && !starting.get().has(p.candidate)).map(checkStart));
}

/** With a daemon behind the page's server, follows it: its runs while it answers, its health while not. */
export async function detectPaperService(): Promise<void> {
  await polled(poll, () => paperService.get() === "absent" ? null : phoneNow() ? PHONE_POLL_MS : POLL_MS).read();
}

type Started = { paper_id: number; symbols: string[] };
/** What became of a start by its operation ID: its run, or whether it is still under way. */
const lookUp = (op: string, machine: Place) =>
  paperApi<{ run: Started | null; starting?: boolean }>(`${viaHere(machine)}/starts?op_id=${encodeURIComponent(op)}`);

/** A machine's starts that said once they have no run: a request can still be on its way there at the first look. */
const missing = new Set<string>();
async function checkStart(p: PendingStart): Promise<void> { // an unanswered start, never resent
  const place = p.machine ?? null, where = p.machine ? ` on ${p.machine}` : "";
  const prior = await lookUp(p.op_id, place).catch((error) => error instanceof ApiError && error.code === "EXEC_REMOTE_UNCONFIGURED" ? "gone" as const : null);
  if (prior === "gone") {
    confirmStart(p.op_id);
    say(`Paper start not confirmed · ${p.candidate}${where} · the machine is no longer registered: look for its run there`, true);
  } else if (prior?.run) confirmStart(p.op_id);
  else if (prior && !prior.starting && listingAt(place)?.starting.includes(p.candidate) === false) {
    if (p.machine && !missing.has(p.op_id)) { missing.add(p.op_id); return; }
    // No record of it and the version is not starting: it never reached the daemon, or failed before it was recorded,
    // and no run will come of it. Said once, and the command dropped: a click again is a new start. While the version
    // is still starting, it is asked again later.
    confirmStart(p.op_id);
    say(`Paper start not confirmed · ${p.candidate}${where} · no run was recorded; start it again`, true);
  }
}

const AGAIN_MS = 15_000;
let asked = 0;
/** Looks up the starts on machines that this tab has no answer to, each while its machine answers. */
async function askAgain(): Promise<void> {
  const now = Date.now(), open = unconfirmedStarts().filter((p) => p.machine && !starting.get().has(placed(p.machine, p.candidate))
    && !machineOf(p.machine)?.paper.error);
  if (!open.length || now - asked < AGAIN_MS) return;
  asked = now;
  await Promise.all(open.map(checkStart));
}
/** The version's run that has not been sealed yet, if any (one per version at a time). */
export const activeRun = (listing: Listing | null, candidate: string) =>
  listing?.runs.find((r) => r.candidate === candidate && ACTIVE.has(r.state));

/** Why nothing can be asked of the machine `place` now, or null: it did not answer, has not been read yet, or is no longer
 *  registered. */
export function unreachable(place: Place, all: readonly Machine[] = machines.get() ?? []): string | null {
  if (place === null) return null;
  const machine = all.find((m) => m.name === place);
  return !machine ? `${place} is not registered` : machine.paper.error ? `${place} is not answering` : machine.paper.value ? null : `${place} is being read`;
}

/** Which other Paper lifecycle operation holds the one lock every start, stop, resume and delete takes on the computer
 *  `place` (paper/recovery.py), as its listing last said and this page's starts, stops and resumes in flight, and when
 *  `action` (Start, Resume or Delete) opens again; or null. An operation meanwhile waits and is refused
 *  PAPER_LIFECYCLE_BUSY. `own` is what the action is for and its own button already shows: a version's start, or a
 *  run (runKey). A run ended and not yet sealed or resumed by the daemon counts (paper/serve.py tick), unless its recovery
 *  was refused: that is retried only briefly each tick and waits on the user. */
export function lifecycleBusy(listing: Listing | null, action: string, own: { candidate?: string; run?: string },
                              { starts, stops, resumes }: Held = held(), place: Place = null): string | null {
  const mine = [...starts.keys()].map(placeOf).filter((s) => s.machine === place).map((s) => s.id);
  const other = [...listing?.starting ?? [], ...mine].find((c) => c !== own.candidate);
  if (other) return `${other} is being started; ${action} opens once it runs`;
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
export function startBlocked(listing: Listing | null, candidate: string, now: Held = held(), place: Place = null, own: Listing | null = here.get()): string | null {
  if (place !== null && listing && (!listing.start || !own?.start || listing.start.format !== own.start.format))
    return `${place} runs ${listing.start ? `version ${listing.start.version}` : "an earlier version"}, which does not take a start from this computer: release the same version there`;
  return listing?.memory?.full ? `No room for another paper run${place ? ` on ${place}` : ""}: ${listing.memory.full}` : lifecycleBusy(listing, "Start", { candidate }, now, place);
}
/** This page's starts, stops and resumes in flight: as they stand, or read in a render so that it follows them. */
type Held = { starts: ReadonlyMap<string, number>; stops: ReadonlySet<string>; resumes: ReadonlySet<string> };
const held = (): Held => ({ starts: starting.get(), stops: stopping.get(), resumes: resuming.get() });
const useHeld = (): Held => ({ starts: useAtom(starting), stops: useAtom(stopping), resumes: useAtom(resuming) });
export function useLifecycleBusy(action: string, own: { candidate?: string; run?: string }): string | null {
  const place = own.run ? placeOf(own.run).machine : null, listing = useListingAt(place), now = useHeld(), away = unreachable(place, useMachines());
  return away ?? lifecycleBusy(listing, action, own, now, place);
}
/** Why a start of `candidate` at a place would be refused now, for every place at once. */
export function useStartBlocks(candidate: string): (place: Place) => string | null {
  const own = useAtom(here), all = useMachines(), now = useHeld();
  return (place) => unreachable(place, all) ?? startBlocked(listingAt(place, own, all), candidate, now, place, own);
}
export const useStartBlocked = (candidate: string, place: Place = null) => useStartBlocks(candidate)(place);
/** The same where "Run paper…" still asks where: null while any place would take it. */
export function useStartClosed(candidate: string): string | null {
  const block = useStartBlocks(candidate), here = block(null);
  return useMachines().some((m) => block(m.name) === null) ? null : here;
}

/** Reads again what `place` lists. */
export const refresh = async (place: Place | undefined) => { if (place) await readMachine(place).catch(() => null); else await refreshRuns(); };

/** Starts a run of `candidate` at `place`: with the contracts of its last research replay, or the ones given; the
 *  Runs page then shows it, or on a phone the run's page. */
export async function startPaper(candidate: string, scope: Scope = {}, place: Place = null): Promise<boolean> {
  const at = placed(place, candidate), where = place ? ` on ${place}` : "", title = `Paper run not started · ${candidate}${where}`;
  if (starting.get().has(at)) return false;
  if (isStarting(candidate, starting.get(), listingAt(place), place)) {  // from another page or device: the daemon would refuse it the same way
    refuse(title, new ApiError("PAPER_RUN_ACTIVE", `${candidate} is already starting${where}`));
    return false;
  }
  // A start whose answer was lost may be running where it was sent: the version starts nowhere else until that is known.
  const lost = unconfirmedStarts(), elsewhere = lost.find((p) => p.candidate === candidate && (p.machine ?? null) !== place && !starting.get().has(placed(p.machine, candidate)));
  if (elsewhere) {
    refuse(title, new ApiError("PAPER_RUN_ACTIVE", `Whether ${candidate} started on ${placeName(elsewhere.machine)} is not known yet: its answer was lost, and it is being looked up there.`));
    return false;
  }
  starting.set(new Map([...starting.get(), [at, Date.now()]]));
  const pending = pendingStart(candidate, scope, place), before = lost.some((p) => p.op_id === pending.op_id);
  let answered = false;
  try {
    const prior = await lookUp(pending.op_id, place);
    if (prior.starting && !prior.run) throw new ApiError("PAPER_UNAVAILABLE", `This start is still under way${where}; its run is listed once it is accepted.`);
    answered = true;
    // A start this page asked for before may have been accepted already; a new one is not sent while it could only be refused.
    const listing = listingAt(place), limit = prior.run ? null : unreachable(place) ?? startBlocked(listing, candidate, held(), place);
    if (limit) throw new ApiError(listing?.memory?.full ? "PAPER_MEMORY_FULL" : "PAPER_LIFECYCLE_BUSY", `${limit}. Then start this again.`);
    const run = prior.run ?? await paperApi<Started>(`${viaHere(place)}/runs`, { method: "POST", body: { candidate, ...scope, op_id: pending.op_id } });
    confirmStart(pending.op_id);
    const listed = run.symbols.length > 4 ? `${run.symbols.slice(0, 3).join(", ")} and ${run.symbols.length - 3} more` : run.symbols.join(", ");
    say(`Paper start accepted · ${candidate}${where} · ${listed} · checking server status`);
    await refresh(place);
    const key = placed(place, run.paper_id);
    if (phoneNow()) openRun({ kind: "paper", id: key });
    else {
      const started = paperRuns.get()?.runs.find((r) => runKey(r) === key);
      if (started) chooseRun(started);
      showRunsPage();
    }
    return true;
  } catch (error) {
    // A refusal settles this start, but one of the look-up itself says nothing of a start sent before.
    if (error instanceof ApiError && (answered || !before) && !unsettled(error.code)) confirmStart(pending.op_id);
    if (error instanceof ApiError && error.code === "NO_LAST_REPLAY") startDialog.set(candidate);
    else refuse(title, error);
    return false;
  } finally {
    starting.set(new Map([...starting.get()].filter(([key]) => key !== at)));
  }
}

/** Whether `run` is being stopped: a stop asked from this page and not yet answered, or one the listing shows. */
export const isStopping = (run: PaperRun, asked: ReadonlySet<string> = stopping.get()) => asked.has(runKey(run)) || run.state === "stopping";
export const useStopping = (run: PaperRun | undefined) => { const asked = useAtom(stopping); return run !== undefined && isStopping(run, asked); };
