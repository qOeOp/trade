// Only unresolved user commands live here. The server owns run and account state.
import type { Place } from "./place";
import { tabStorage } from "./storage";

export type Scope = { symbols?: string[]; universe?: "pool" };
/** `machine`: the remote machine it was sent to, none for this computer. */
export type PendingStart = { op_id: string; candidate: string; scope: Scope; machine?: string };
const KEY = "trade.paper.pending@1";
const memory = new Map<string, PendingStart>();
// Answers that leave a start's effect unknown, so its command is kept and asked about on the next page load: the
// daemon out of reach, a failure without its answer, a sign-in to finish. Any other answer settles it, a refusal
// included. PAPER_RUN_ACTIVE does too: another run of the version (or this very start, still under way) holds it,
// and sending it again once that run ends would start a run nobody asked for then.
const UNSETTLED = new Set(["PAPER_UNAVAILABLE", "PAPER_FAILED", "AUTH_REQUIRED", "EXEC_RESPONSE_UNKNOWN"]);
export const unsettled = (code: string) => UNSETTLED.has(code);
const identity = (candidate: string, scope: Scope, machine: Place | undefined) => JSON.stringify([candidate, scope.symbols ?? null, scope.universe ?? null, machine ?? null]);

const valid = (value: PendingStart | null): value is PendingStart =>
  !!value && typeof value.op_id === "string" && typeof value.candidate === "string" && !!value.scope &&
  (value.machine === undefined || typeof value.machine === "string") &&
  (value.scope.symbols === undefined || (Array.isArray(value.scope.symbols) && value.scope.symbols.every((s) => typeof s === "string"))) &&
  (value.scope.universe === undefined || value.scope.universe === "pool");
const persist = () => tabStorage.set(KEY, memory.size ? JSON.stringify([...memory.values()]) : null);

export function unconfirmedStarts(): PendingStart[] {
  try {
    const saved: unknown = JSON.parse(tabStorage.get(KEY) ?? "[]");
    if (Array.isArray(saved)) for (const value of saved as (PendingStart | null)[]) if (valid(value)) memory.set(value.op_id, value);
  } catch { /* blocked or malformed storage keeps this page's in-memory pending commands */ }
  return [...memory.values()];
}

export function pendingStart(candidate: string, scope: Scope, machine: Place = null): PendingStart {
  const prior = unconfirmedStarts().find((p) => identity(p.candidate, p.scope, p.machine) === identity(candidate, scope, machine));
  if (prior) return prior;
  const next = { op_id: `paper-web:${crypto.randomUUID()}`, candidate, scope, ...(machine ? { machine } : {}) };
  memory.set(next.op_id, next);
  persist();
  return next;
}

export function confirmStart(op: string): void {
  unconfirmedStarts();  // the rest of the tab's stored commands, which the one key rewritten keeps
  memory.delete(op);
  persist();
}
