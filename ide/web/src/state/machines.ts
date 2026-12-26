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
/** The "Remote machines" dialog: open on its list, or on registering one; `back`: the version whose "Run paper" opens
 *  again once it closes. */
export const machinesDialog = atom<{ page: "list" | "register"; back?: string } | null>(null);

const take = (next: readonly Machine[]) => machines.set(shared(machines.get(), next));
const url = (name = "") => `/api/exec/machines${name && `/${name}`}`;
let poll: Poll | null = null;
/** Reads them now and goes on reading them; nothing on the release host's own page, which has none. */
export async function readMachines(): Promise<void> {
  if (executionPlane()) return;
  if (poll) return poll.read();
  poll = polled(() => serviceApi<{ machines: Machine[] }>("EXEC", url()).then((found) => found.machines, () => null), (found) => {
    const now = found ?? machines.get();
    return now?.some((m) => m.reading) ? READING_MS : now?.length ? POLL_MS : NONE_MS;
  }, (found) => { if (found) take(found); });
  await poll.read();
}

/** Asks the machine `name` now, a start's last look and the dialog's Check, and takes what it said. */
export async function readMachine(name: string): Promise<Machine> {
  const found = await serviceApi<Machine>("EXEC", url(name));
  take((machines.get() ?? []).map((m) => (m.name === name ? found : m)));
  return found;
}

/** Its runs as the page lists them: each knows its machine, and when that last answered while it does not. */
export const machineRuns = (m: Machine): PaperRun[] =>
  (m.paper.value?.runs ?? []).map((run) => ({ ...run, machine: m.name, ...(m.paper.error ? { unread: (m.paper.at ?? 0) * 1000 } : {}) }));

export type Proposed = { name: string; host: string; port: number; line: string };
/** Makes a login key for a machine and reads its host key; `line` is what the user runs on the host. Nothing is sent to the
 *  machine until `confirmMachine` is given what the host printed. */
export const proposeMachine = (body: { name: string; host: string; port: number }) => paperApi<Proposed>("/machines", { method: "POST", body });
export async function confirmMachine(name: string, printed: string): Promise<void> {
  await paperApi(`/machines/${name}/confirm`, { method: "POST", body: { printed } });
  await readMachines();
}
/** Forgets a machine; `unread` says to also when it cannot say whether it has runs. The line withdraws its login there. */
export async function removeMachine(name: string, unread: boolean): Promise<string | null> {
  const { line } = await paperApi<{ line: string | null }>(`/machines/${name}/remove`, { method: "POST", body: { unread } });
  take((machines.get() ?? []).filter((m) => m.name !== name));
  return line;
}
