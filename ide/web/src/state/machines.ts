// The registered remote machines as this page last read them (ide/research_graph/machines.py): what each one's Paper and
// Live list, when that was read and why the latest read failed. A machine that does not answer keeps what it last said.
// state/paper.ts lists their Paper runs beside this computer's, state/liveTrading.ts their Live runs.
import { paperApi, type Listing, type PaperRun } from "../lib/paperApi";
import { executionPlane } from "../lib/plane";
import { polled, type Poll } from "../lib/polled";
import { shared } from "../lib/shared";
import { serviceApi } from "../lib/transport";
import { atom, useAtom } from "./atom";

/** What a machine's Paper or Live last listed, `at` seconds; `error` is why the latest read failed. */
type Part<T> = { at: number | null; value: T | null; error: { code: string; message: string } | null };
/** A registration that cannot be used has no address and no fingerprint. */
export type Machine = {
  name: string; host: string | null; port: number | null; fingerprint: string | null; reading: boolean;
  paper: Part<Listing>; live: Part<unknown>;
};

const POLL_MS = 5000, READING_MS = 1500, NONE_MS = 30_000;
/** Null until they are first read. */
export const machines = atom<readonly Machine[] | null>(null);
export const useMachines = () => useAtom(machines) ?? NONE;
const NONE: readonly Machine[] = [];
export const machineOf = (name: string) => machines.get()?.find((m) => m.name === name);
/** The "Remote machines" dialog: open on its list, or on registering one; `back` opens again the dialog that gave way to it,
 *  once it closes. */
export const machinesDialog = atom<{ page: "list" | "register"; back?: () => void } | null>(null);

// What each machine says while this page's own server does not answer: nothing newer than it last said.
export const LOST = { code: "EXEC_PAGE_UNAVAILABLE", message: "This page's own server does not answer, so no machine can be read." };
// One unanswered list may be a blip.
const MISSES = 2;
let missed = 0;
/** Whether the page's own server stopped answering for them, before the first read too. */
export const machinesLost = atom(false);
const lose = () => {
  const all = machines.get();
  if (++missed < MISSES) return;
  machinesLost.set(true);
  if (all) take(all.map((m) => ({ ...m, reading: false, paper: { ...m.paper, error: LOST }, live: { ...m.live, error: LOST } })));
};
/** What a machine says while this page's server, started again, has not read it yet. */
const AGAIN = { code: "EXEC_MACHINE_READING", message: "It is being read again." };
/** A part the page's server has nothing of keeps what this page last read; a host with no Live has none to keep. */
const kept = <T,>(next: Part<T>, had: Part<T> | undefined): Part<T> =>
  next.value === null && had?.value && next.error?.code !== "LIVE_NOT_CONFIGURED" ? { at: had.at, value: had.value, error: next.error ?? AGAIN } : next;
const take = (next: readonly Machine[]) => machines.set(shared(machines.get(), next.map((m) => {
  const had = machineOf(m.name);
  return had && had.fingerprint === m.fingerprint ? { ...m, paper: kept(m.paper, had.paper), live: kept(m.live, had.live) } : m;
})));
const url = (name = "") => `/api/exec/machines${name && `/${name}`}`;
let poll: Poll | null = null;
/** Counts what this page changed or read of one machine: a list asked for before the last of them is older, and read again. */
let changes = 0;
async function readList(): Promise<Machine[] | null> {
  for (;;) {
    const at = changes, found = await serviceApi<{ machines: Machine[] }>("EXEC", url()).then((r) => r.machines, () => null);
    if (at === changes) return found;
  }
}
/** Reads them now and goes on reading them; nothing on the release host's own page, which has none. */
export async function readMachines(): Promise<void> {
  if (executionPlane()) return;
  if (poll) return poll.read();
  poll = polled(readList, (found) => {
    const now = found ?? machines.get();
    return now?.some((m) => m.reading) ? READING_MS : now?.length ? POLL_MS : NONE_MS;
  }, (found) => { if (found) { missed = 0; machinesLost.set(false); take(found); } else lose(); });
  await poll.read();
}

/** Asks the machine `name` now, a start's last look and the dialog's Check, and takes what it said. */
export async function readMachine(name: string): Promise<Machine> {
  const found = await serviceApi<Machine>("EXEC", url(name));
  changes += 1;
  // A list taken meanwhile may have read it later than this answer did.
  const newer = <T,>(now: Part<T>, had: Part<T>) => (had.at ?? 0) <= (now.at ?? 0) ? now : now.at === null && now.error ? { ...had, error: now.error } : had;
  take((machines.get() ?? []).map((m) => (m.name === name ? { ...found, paper: newer(found.paper, m.paper), live: newer(found.live, m.live) } : m)));
  return found;
}

/** Why nothing is heard of a machine, after its name: a changed host key is said, since something else may be answering. */
export const awayText = (error: { code: string }) => error.code === "EXEC_REMOTE_HOST_KEY" ? "shows another host key than the registered one"
  : error.code === LOST.code ? "cannot be read: this page's own server does not answer"
  : error.code === AGAIN.code ? "is being read again" : "is not answering";

/** Its runs as the page lists them: each knows its machine, and when that last answered while it does not. */
export const machineRuns = (m: Machine): PaperRun[] =>
  (m.paper.value?.runs ?? []).map((run) => ({ ...run, machine: m.name, ...(m.paper.error ? { unread: (m.paper.at ?? 0) * 1000, away: awayText(m.paper.error) } : {}) }));

export type Proposed = { name: string; host: string; port: number; line: string };
/** Makes a login key for a machine and reads its host key; `line` is what the user runs on the host. Nothing is sent to the
 *  machine until `confirmMachine` is given what the host printed. */
export const proposeMachine = (body: { name: string; host: string; port: number }) => paperApi<Proposed>("/machines", { method: "POST", body });
export async function confirmMachine(name: string, printed: string): Promise<void> {
  await paperApi(`/machines/${name}/confirm`, { method: "POST", body: { printed } });
  changes += 1;
  await readMachines();
}
/** Forgets a machine; `unread` says to also when it cannot say whether it has runs. The line withdraws its login there. */
export async function removeMachine(name: string, unread: boolean): Promise<string | null> {
  const { line } = await paperApi<{ line: string | null }>(`/machines/${name}/remove`, { method: "POST", body: { unread } });
  changes += 1;
  take((machines.get() ?? []).filter((m) => m.name !== name));
  return line;
}
