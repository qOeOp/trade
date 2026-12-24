import { atom, useAtom } from "./atom";
import { sessionRequired } from "./session";
import { LIVE_UNAVAILABLE, type LiveTradingActions, type LiveTradingView } from "../model/liveTrading";
import { liveHomePresentation } from "../model/liveTradingMap";
import { brakeFraction, durationSeconds } from "../model/liveSettings";
import { liveApi, LiveApiError } from "../lib/liveTradingApi";
import { createLiveCommands, newLiveRunId, type LiveRequest } from "../lib/liveTradingCommands";
import { askPassphrase } from "../lib/livePassphrase";
import { polled, type Poll } from "../lib/polled";
import type { LiveHomeDto, LiveRunDto } from "../lib/liveTradingDto";

/** `read` is false, and the view's reason `LIVE_READING`, until the first read of Live has answered or failed, so that
 *  state is not taken for a failed read. */
export const liveTrading = atom<{ view: LiveTradingView; actions: LiveTradingActions; read: boolean }>({ view: { ...LIVE_UNAVAILABLE, reason: "LIVE_READING", notice: "Reading Live." }, actions: {}, read: false });
export const useLiveTrading = () => useAtom(liveTrading);
let home: LiveHomeDto | null = null, readError: string | null = null, readCode: string | null = null, commandNotice: string | null = null;
let reading: Promise<void> | null = null, poll: Poll | null = null, read = false;
const reviews = new Map<string, LiveRunDto>(), requests = new Map<string, LiveRequest>(), inspecting = new Map<string, Promise<void>>();
const safeError = (error: unknown) => error instanceof LiveApiError ? error : new LiveApiError("LIVE_UNAVAILABLE", "Live observations are unavailable. Previously received facts may be stale.");
const recordError = (error: LiveApiError) => {
  if (error.code === "AUTH_REQUIRED") sessionRequired.set(true);
  commandNotice = `${error.code} · ${error.message}`; publish();
};
const client = createLiveCommands({
  onRequest: (request) => {
    requests.set(request.request_id, request);
    if (request.outcome === "effect_recorded" || request.outcome === "refused") commandNotice = null;
    const answered = [...requests.values()].filter((r) => r.outcome === "effect_recorded" || r.outcome === "refused");
    for (const old of answered.slice(0, -5)) requests.delete(old.request_id);
    publish();
  }, onDrop: (id) => { requests.delete(id); publish(); }, onError: recordError, refresh: () => readLiveHome(),
});

const perRun = (action: "preflight" | "start" | "stop" | "reconcile", id: string, extra = {}) =>
  client.invoke(action, `/runs/${encodeURIComponent(id)}/${action}`, { run_id: id }, () => extra);
const writes: LiveTradingActions = {
  saveCredentials: (input) => client.invoke("credential_save", "/credentials", {}, () => input),
  removeCredential: (ref, environment) => client.invoke("credential_remove", `/credentials/${encodeURIComponent(ref)}/remove`, { credential_ref: ref }, () => ({ environment })),
  prepare: (input) => {
    const id = newLiveRunId(), credential = home?.credentials[input.environment].find((item) => item.selected && !item.removed);
    const seconds = durationSeconds(input.values.duration_seconds ?? null);  // anything else is sent as typed: Live refuses it
    return client.invoke("prepare", "/runs", { run_id: id }, () => ({
      run_id: id, candidate: input.candidate, symbols: [...input.symbols], credential_ref: credential?.credential_ref ?? "",
      config: { environment: input.environment, drawdown_brake: String(brakeFraction(input.values.drawdown_brake ?? "")),
        duration_seconds: seconds === undefined ? Number(input.values.duration_seconds) : seconds,
        leverage: input.values.leverage },
    }));
  },
  preflight: (id) => perRun("preflight", id),
  start: async (id, source) => {
    // A restart needs none, but the page cannot tell one from a first start: the host does not read it then.
    const passphrase = home?.execution_only ? await askPassphrase("Start this run with real orders?") : undefined;
    if (passphrase === null) return;
    return perRun("start", id, { confirm_real_orders: source, ...(passphrase === undefined ? {} : { passphrase }) });
  },
  stop: async (id) => { await perRun("stop", id); }, reconcile: async (id) => { await perRun("reconcile", id); },
  resend: (id) => client.resend(id),
};
// Notification settings are not account operations: no request ID, so a plain call and a fresh read.
const notifyCall = (path: string, body: Record<string, unknown>) => async (): Promise<string | null> => {
  try {
    // The remote host's execution-only control takes a notification change (not a test message) with its passphrase.
    const passphrase = home?.execution_only && path !== "/notify/test" ? await askPassphrase("Change this host's notifications?") : undefined;
    if (passphrase === null) return "Cancelled: nothing was sent.";
    await liveApi(path, { body: passphrase === undefined ? body : { ...body, passphrase } }); return null;
  }
  catch (error) { const failed = safeError(error); if (failed.code === "AUTH_REQUIRED") sessionRequired.set(true); return `${failed.code} · ${failed.message}`; }
  finally { await readLiveHome(); }
};
const notifyWrites: LiveTradingActions = {
  saveNotify: (token) => notifyCall("/notify/telegram", { bot_token: token })(),
  testNotify: notifyCall("/notify/test", {}), removeNotify: notifyCall("/notify/remove", {}),
};

function publish(): void {
  const view = home ? liveHomePresentation(home, reviews) : { ...LIVE_UNAVAILABLE };
  if (readError) { view.availability = "unavailable"; view.reason = readCode; }
  view.notice = readError ?? commandNotice ?? view.notice;
  view.requests = [...requests.values()];
  // STOP remains available during a release or failed observation; the server rechecks it under the custody lock.
  const retained = home ? { stop: writes.stop, resend: writes.resend } : {};
  liveTrading.set({ view, actions: { ...(home?.write_enabled && !readError ? writes : {}), ...retained, ...(home && !readError ? notifyWrites : {}),
    refresh: refreshLiveTrading, inspect: inspectLiveRun }, read });
}

async function readLiveHome(): Promise<void> {
  if (reading) return reading;
  reading = (async () => {
    try { home = await liveApi<LiveHomeDto>(""); readError = null; readCode = null; }
    catch (error) {
      const failed = safeError(error);
      readCode = failed.code;
      if (failed.code === "AUTH_REQUIRED") sessionRequired.set(true);
      readError = `${failed.code} · ${failed.message}${home ? " Showing previously received facts." : ""}`;
    }
    read = true;
    publish();
  })();
  try { await reading; } finally { reading = null; }
}

async function inspectLiveRun(id: string): Promise<void> {
  const current = inspecting.get(id);
  if (current) return current;
  const work = (async () => {
    try { reviews.set(id, await liveApi<LiveRunDto>(`/runs/${encodeURIComponent(id)}`)); }
    catch (error) { recordError(safeError(error)); }
    publish();
  })();
  inspecting.set(id, work);
  try { await work; } finally { inspecting.delete(id); }
}

/** Startup, visibility changes and manual refresh read only; none sends a command again. */
export async function refreshLiveTrading(): Promise<void> { await (poll ? poll.read() : readLiveHome()); }
/** What an IDE without Live answers: none here, or no remote host registered. It does not change by itself. */
const NO_LIVE = ["LIVE_NOT_CONFIGURED", "EXEC_REMOTE_UNCONFIGURED"];
/** Reads Live every 15 s, except on an IDE that has shown none (NO_LIVE): the page asks again when refreshed or reloaded. */
export async function detectLiveTrading(): Promise<void> {
  if (poll) return;
  poll = polled(readLiveHome, () => !home && NO_LIVE.includes(readCode ?? "") ? null : 15_000);
  await poll.read();
}
