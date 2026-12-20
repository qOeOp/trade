// The ledger's confirmations, which only the user makes, on the IDE's own pages (docs/plans/product-distribution-
// 20261208.zh.md §4.4): connecting DoltHub later. An address can open one (`?confirm=dolthub`), as the Agent's
// tools link to it; nothing else confirms them.
import { atom, useAtom } from "./atom";

export type LedgerPage = "dolthub";
const PAGES = new Set<string>(["dolthub"]);

const open = atom<LedgerPage | null>(null);
export const useLedgerPage = () => useAtom(open);
export const openLedgerPage = (page: LedgerPage) => open.set(page);

/** Closes the page and takes its name out of the address, so a reload does not open it again. */
export function closeLedgerPage(): void {
  open.set(null);
  const url = new URL(window.location.href);
  if (url.searchParams.has("confirm")) {
    url.searchParams.delete("confirm");
    window.history.replaceState(window.history.state, "", url);
  }
}

/** The page the address asks for, once at start. */
export function openLinkedLedgerPage(): void {
  const asked = new URLSearchParams(window.location.search).get("confirm");
  if (asked && PAGES.has(asked)) open.set(asked as LedgerPage);
}
