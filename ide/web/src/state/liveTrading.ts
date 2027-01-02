// Live as the page shows it: the control of this page's own server, or on a workstation those of the registered remote
// machines (state/machines.ts reads them, one apart from the other), their runs in one list. An action goes to the control
// of the run it names; the launch page and the Live settings work with one place at a time (state/liveWorkspace.ts).
import { atom, useAtom } from "./atom";
import { LOST, machines, machinesLost, readMachine, readMachines, type Machine } from "./machines";
import { liveAt, type LiveState } from "../model/livePlaces";
import { LIVE_UNAVAILABLE, type LiveTradingActions, type LiveTradingView } from "../model/liveTrading";
import type { LiveHomeDto } from "../lib/liveTradingDto";
import { placeOf, type Place } from "../lib/place";
import { remoteLive } from "../lib/plane";
import { polled, type Poll } from "../lib/polled";
import { liveFailure, livePlace, READING, type LiveRead } from "./livePlace";

export const liveTrading = atom<LiveState>({ view: READING, actions: {}, read: false, places: [] });
export const useLiveTrading = () => useAtom(liveTrading);
/** The remote machine the launch page and the Live settings work with, once chosen. Not stored. */
export const liveMachine = atom<Place>(null);

const controls = new Map<Place, ReturnType<typeof livePlace>>();
let poll: Poll | null = null;

/** The action of the run's own control. */
const byRun = (state: () => LiveState, name: "preflight" | "start" | "stop" | "reconcile" | "inspect") =>
  async (id: string, ...rest: unknown[]) => {
    const act = liveAt(state(), placeOf(id).machine).actions[name] as ((...given: unknown[]) => Promise<never>) | undefined;
    return act?.(id, ...rest);
  };
const offered = ["preflight", "start", "stop", "reconcile", "inspect"] as const;

function publish(): void {
  const places = [...controls.values()].map((control) => control.shown());
  if (!remoteLive()) { const [own] = places; if (own) liveTrading.set({ view: own.view, actions: own.actions, read: own.read, places }); return; }
  const lost = machines.get() === null && machinesLost.get(), read = lost || machines.get() !== null && places.every((place) => place.read), ready = places.filter((place) => place.view.availability === "ready");
  const view: LiveTradingView = !places.length ? { ...LIVE_UNAVAILABLE, reason: lost ? LOST.code : read ? "EXEC_REMOTE_UNCONFIGURED" : READING.reason, notice: lost ? LOST.message : read ? null : READING.notice } : {
    // A place that does not answer says so on its own runs and where a run is started, not over the others' runs.
    ...(ready[0] ?? places[0]!).view, availability: ready.length ? "ready" : "unavailable",
    credentials: { live: places.flatMap((place) => place.view.credentials.live), demo: places.flatMap((place) => place.view.credentials.demo) },
    runs: places.flatMap((place) => place.view.runs), requests: places.flatMap((place) => place.view.requests),
    notify: (places.find((place) => place.view.notify?.lastError) ?? ready[0])?.view.notify ?? null,
  };
  const any = offered.filter((name) => places.some((place) => place.actions[name]));
  const actions: LiveTradingActions = { ...Object.fromEntries(any.map((name) => [name, byRun(() => liveTrading.get(), name)])), refresh: refreshLiveTrading,
    resend: async (id) => await liveTrading.get().places.find((place) => place.view.requests.some((r) => r.request_id === id))?.actions.resend?.(id) ?? null };
  liveTrading.set({ view, actions, read, places });
}

/** What a machine's last read says of its Live; null before the first. */
const readOf = ({ live }: Machine): LiveRead | null => live.error ?? (live.value ? { home: live.value as LiveHomeDto } : null);
/** Takes the machines as they were last read: one registered since joins, one removed goes. */
function takeMachines(all: readonly Machine[]): void {
  // A name registered again is another machine: what the one before it said, and its being chosen, are not its.
  for (const [name, key] of keys) if (!all.some((machine) => machine.name === name && machine.fingerprint === key)) {
    controls.delete(name); taken.delete(name); keys.delete(name);
    if (liveMachine.get() === name) liveMachine.set(null);
  }
  for (const machine of all) {
    keys.set(machine.name, machine.fingerprint);
    if (!controls.has(machine.name)) controls.set(machine.name, livePlace(machine.name, () => readMachine(machine.name).then(() => {}, () => {}), publish));
    const found = readOf(machine), had = taken.get(machine.name);
    if (!found || (had && had.live === machine.live)) continue;
    taken.set(machine.name, machine);
    // An unreachable machine still lists what it last said, which this page may not have read.
    if (!("home" in found) && machine.live.value && machine.live.value !== had?.live.value) controls.get(machine.name)!.take({ home: machine.live.value as LiveHomeDto });
    controls.get(machine.name)!.take(found);
  }
  publish();
}
const taken = new Map<string, Machine>(), keys = new Map<string, string | null>();

let reading: Promise<void> | null = null, without = false, listed = false;
async function readOwn(): Promise<void> {
  if (reading) return reading;
  if (!controls.has(null)) controls.set(null, livePlace(null, readOwn, publish));
  const own = controls.get(null)!;
  reading = own.api<LiveHomeDto>("").then((home) => { listed = true; without = false; own.take({ home }); }, (error: unknown) => {
    const failed = liveFailure(error);
    without = !listed && failed.code === "LIVE_NOT_CONFIGURED";
    own.take(failed);
  });
  try { await reading; } finally { reading = null; }
}

/** Startup, visibility changes and manual refresh read only; none sends a command again. */
export async function refreshLiveTrading(): Promise<void> {
  if (!remoteLive()) { await (poll ? poll.read() : readOwn()); return; }
  await readMachines();
  await Promise.all((machines.get() ?? []).map((machine) => readMachine(machine.name).catch(() => {})));
}
/** Reads Live every 15 s, except on an IDE that has shown none: it does not change by itself, so the page asks again when
 *  refreshed or reloaded. The machines are read with their Paper (state/machines.ts). */
export async function detectLiveTrading(): Promise<void> {
  if (poll) return;
  if (remoteLive()) { machines.subscribe(() => takeMachines(machines.get() ?? [])); machinesLost.subscribe(publish); await readMachines(); return; }
  poll = polled(readOwn, () => without ? null : 15_000);
  await poll.read();
}
