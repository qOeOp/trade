// The Live control of one place, this page's own server or a registered remote machine: what it last listed, the commands
// sent to it and how they were answered. A run is known to the page by its machine and its ID there (lib/place.ts), so
// every command goes to the control that lists the run. state/liveTrading.ts puts the places together.
import { sessionRequired } from "./session";
import { machineOf } from "./machines";
import { LIVE_UNAVAILABLE, type LiveTradingActions, type LiveTradingView } from "../model/liveTrading";
import type { LivePlace } from "../model/livePlaces";
import { liveHomePresentation } from "../model/liveTradingMap";
import { brakeFraction, durationSeconds } from "../model/liveSettings";
import { liveApiAt, LiveApiError } from "../lib/liveTradingApi";
import { createLiveCommands, newLiveRunId, type LiveRequest } from "../lib/liveTradingCommands";
import { askPassphrase } from "../lib/livePassphrase";
import { placed, placeOf, type Place } from "../lib/place";
import type { LiveHomeDto, LiveRunDto } from "../lib/liveTradingDto";

/** What a read of the control answered: its listing, or why there is none. */
export type LiveRead = { home: LiveHomeDto } | { code: string; message: string };
export const READING: LiveTradingView = { ...LIVE_UNAVAILABLE, reason: "LIVE_READING", notice: "Reading Live." };
export const liveFailure = (error: unknown) => error instanceof LiveApiError ? error : new LiveApiError("LIVE_UNAVAILABLE", "Live observations are unavailable. Previously received facts may be stale.");

/** Which host takes what the user types: the machine's name, its address and the host key it was registered with. */
const hostOf = (machine: Place): [string, string][] => {
  const found = machine ? machineOf(machine) : undefined;
  return found ? [["Machine", found.name], ["Address", `${found.host}:${found.port}`], ["Host key", found.fingerprint ?? ""]] : [["Machine", "this host"]];
};

/** `refresh` reads the control again and hands what it answered to `take`; `changed` says there is something new. */
export function livePlace(machine: Place, refresh: () => Promise<void>, changed: () => void) {
  const api = liveApiAt(machine), at = (id: string) => placed(machine, id), its = (id: string) => encodeURIComponent(placeOf(id).id);
  let home: LiveHomeDto | null = null, readError: string | null = null, readCode: string | null = null, commandNotice: string | null = null, read = false;
  const reviews = new Map<string, LiveRunDto>(), requests = new Map<string, LiveRequest>(), inspecting = new Map<string, Promise<void>>();
  let shown: LivePlace = { machine, view: READING, actions: {}, read };
  const recordError = (error: LiveApiError) => {
    if (error.code === "AUTH_REQUIRED") sessionRequired.set(true);
    commandNotice = `${error.code} · ${error.message}`; publish();
  };
  const client = createLiveCommands({
    api, runId: at, onRequest: (request) => {
      requests.set(request.request_id, request);
      if (request.outcome === "effect_recorded" || request.outcome === "refused") commandNotice = null;
      const answered = [...requests.values()].filter((r) => r.outcome === "effect_recorded" || r.outcome === "refused");
      for (const old of answered.slice(0, -5)) requests.delete(old.request_id);
      publish();
    }, onDrop: (id) => { requests.delete(id); publish(); }, onError: recordError, refresh,
  });
  const perRun = (action: "preflight" | "start" | "stop" | "reconcile", id: string, extra = {}) =>
    client.invoke(action, `/runs/${its(id)}/${action}`, { run_id: id }, () => extra);
  const writes: LiveTradingActions = {
    saveCredentials: (input) => client.invoke("credential_save", "/credentials", {}, () => input),
    removeCredential: (ref, environment) => client.invoke("credential_remove", `/credentials/${encodeURIComponent(ref)}/remove`, { credential_ref: ref }, () => ({ environment })),
    prepare: (input) => {
      const id = newLiveRunId(), credential = home?.credentials[input.environment].find((item) => item.selected && !item.removed);
      const seconds = durationSeconds(input.values.duration_seconds ?? null);  // anything else is sent as typed: Live refuses it
      return client.invoke("prepare", "/runs", { run_id: at(id) }, () => ({
        run_id: id, candidate: input.candidate, symbols: [...input.symbols], credential_ref: credential?.credential_ref ?? "",
        config: { environment: input.environment, drawdown_brake: String(brakeFraction(input.values.drawdown_brake ?? "")),
          duration_seconds: seconds === undefined ? Number(input.values.duration_seconds) : seconds,
          leverage: input.values.leverage },
      }));
    },
    preflight: (id) => perRun("preflight", id),
    start: async (id, source, unread) => {
      // A restart needs none, but the page cannot tell one from a first start: the host does not read it then.
      const passphrase = home?.execution_only ? await askPassphrase(`Start this run with real orders on ${machine ?? "this host"}?`, hostOf(machine)) : undefined;
      if (passphrase === null) return;
      return perRun("start", id, { confirm_real_orders: source, ...(unread?.length ? { unread } : {}), ...(passphrase === undefined ? {} : { passphrase }) });
    },
    stop: async (id) => { await perRun("stop", id); }, reconcile: async (id) => { await perRun("reconcile", id); },
    resend: (id) => client.resend(id),
  };
  // Notification settings are not account operations: no request ID, so a plain call and a fresh read.
  const notifyCall = (path: string, body: Record<string, unknown>) => async (): Promise<string | null> => {
    try {
      // The remote host's execution-only control takes a notification change (not a test message) with its passphrase.
      const passphrase = home?.execution_only && path !== "/notify/test" ? await askPassphrase(`Change the notifications of ${machine ?? "this host"}?`, hostOf(machine)) : undefined;
      if (passphrase === null) return "Cancelled: nothing was sent.";
      await api(path, { body: passphrase === undefined ? body : { ...body, passphrase } }); return null;
    }
    catch (error) { const failed = liveFailure(error); if (failed.code === "AUTH_REQUIRED") sessionRequired.set(true); return `${failed.code} · ${failed.message}`; }
    finally { await refresh(); }
  };
  const notifyWrites: LiveTradingActions = {
    saveNotify: (token) => notifyCall("/notify/telegram", { bot_token: token })(),
    testNotify: notifyCall("/notify/test", {}), removeNotify: notifyCall("/notify/remove", {}),
  };
  async function inspect(id: string): Promise<void> {
    const current = inspecting.get(id);
    if (current) return current;
    const work = (async () => {
      try { reviews.set(placeOf(id).id, await api<LiveRunDto>(`/runs/${its(id)}`)); }
      catch (error) { recordError(liveFailure(error)); }
      publish();
    })();
    inspecting.set(id, work);
    try { await work; } finally { inspecting.delete(id); }
  }

  function publish(): void {
    const view = home ? liveHomePresentation(home, reviews, machine) : { ...LIVE_UNAVAILABLE };
    if (!read) { view.reason = READING.reason; view.notice = READING.notice; }
    if (readError) { view.availability = "unavailable"; view.reason = machine && readCode === "LIVE_NOT_CONFIGURED" ? "EXEC_LIVE_ABSENT" : readCode; if (machine) view.runs = view.runs.map((run) => ({ ...run, silent: true })); }
    view.notice = readError ?? commandNotice ?? view.notice;
    view.requests = [...requests.values()];
    // STOP remains available during a release or failed observation; the server rechecks it under the custody lock.
    const retained = home ? { stop: writes.stop, resend: writes.resend } : {};
    shown = { machine, view, read, actions: { ...(home?.write_enabled && !readError ? writes : {}), ...retained, ...(home && !readError ? notifyWrites : {}), refresh, inspect } };
    changed();
  }
  /** Takes a read of the control: what an earlier one listed is kept, and said to be old, when this one failed. */
  function take(found: LiveRead): void {
    if ("home" in found) { home = found.home; readError = null; readCode = null; }
    else {
      readCode = found.code;
      if (found.code === "AUTH_REQUIRED") sessionRequired.set(true);
      readError = `${found.code} · ${found.message}${home ? " Showing previously received facts." : ""}`;
    }
    read = true;
    publish();
  }
  return { api, take, shown: () => shown };
}
