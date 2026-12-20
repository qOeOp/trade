// The ledger's confirmations, which only the user makes, on the IDE's own pages (docs/plans/product-distribution-
// 20261208.zh.md §4.4): a move to a later version line, connecting DoltHub later and a second backup location. An
// address can open one (`?confirm=cutover&version=X.Y.Z`, `?confirm=dolthub`), as the setup container's
// CONFIRM_IN_IDE and the Agent's tools link to it; nothing else confirms them. For the status bar, the running
// ledger's page is read every minute: a ledger kept here only, or whose second backup is out of reach.
import { polled, type Answer } from "../lib/polled";
import type { RunningLedger } from "../lib/setupApi";
import { atom, useAtom } from "./atom";

export type LedgerPage = "dolthub" | "backup" | "cutover";
const PAGES = new Set<string>(["dolthub", "backup", "cutover"]);
const POLL_MS = 60_000;

const ledger = atom<RunningLedger | null>(null);
export const useRunningLedger = () => useAtom(ledger);
/** Follows the running ledger's page; a deployment without one (no setup port, the release host) leaves it null. */
export const detectLedger = () => polled("/api/setup/", POLL_MS, (answer: Answer) => {
  const body = answer?.ok ? answer.body as RunningLedger | null : null;
  if (body && typeof body.connect === "object") ledger.set(body);
});
export const showLedger = (value: RunningLedger) => ledger.set(value);

const open = atom<LedgerPage | null>(null);
export const useLedgerPage = () => useAtom(open);
export const openLedgerPage = (page: LedgerPage) => open.set(page);

/** Closes the page and takes its name out of the address, so a reload does not open it again. */
export function closeLedgerPage(): void {
  open.set(null);
  const url = new URL(window.location.href);
  if (url.searchParams.has("confirm")) {
    url.searchParams.delete("confirm");
    url.searchParams.delete("version");
    window.history.replaceState(window.history.state, "", url);
  }
}

/** The version the address names for a move to a later line (the setup container's link). */
export const linkedVersion = () => new URLSearchParams(window.location.search).get("version");

/** The page the address asks for, once at start. */
export function openLinkedLedgerPage(): void {
  const asked = new URLSearchParams(window.location.search).get("confirm");
  if (asked && PAGES.has(asked)) open.set(asked as LedgerPage);
}
