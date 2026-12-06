// The market-import service's status, read through the page's server every minute (the file changes at
// most once a round), its presence as lib/presence.ts says: "absent" when the server has no status file
// (`--market-import`), so the status bar shows nothing; otherwise the last reply, or the refusal when there is no readable status.
import type { Refusal, Reply } from "../model/marketImport";
import { polled, type Answer, type Poll } from "../lib/polled";
import { presence, type Presence } from "../lib/presence";
import { atom, useAtom } from "./atom";

const POLL_MS = 60_000;

type MarketImport = { kind: "checking" } | { kind: "absent" } | { kind: "ready"; reply: Reply } | { kind: "unavailable"; error: Refusal };
const marketImport = atom<MarketImport>({ kind: "checking" });
export const useMarketImport = () => useAtom(marketImport);

const PRESENCE: Record<MarketImport["kind"], Presence> = { checking: "checking", absent: "absent", ready: "present", unavailable: "offline" };

function map(answer: Answer): void {
  const body = answer?.body as (Reply & Partial<Refusal>) | null | undefined;
  const now = presence(PRESENCE[marketImport.get().kind], answer?.status ?? null, !!answer?.ok && !!body);
  if (now === "checking" || now === "absent") marketImport.set({ kind: now });
  else if (now === "present") marketImport.set({ kind: "ready", reply: body as Reply });
  else if (!answer) marketImport.set({ kind: "unavailable", error: { code: "IDE_UNREACHABLE", message: "The page's server did not answer." } });
  else if (!body) marketImport.set({ kind: "unavailable", error: { code: "MARKET_IMPORT_UNREADABLE", message: `HTTP ${answer.status}` } });
  else marketImport.set({ kind: "unavailable", error: { code: body.code ?? "MARKET_IMPORT_UNAVAILABLE", message: body.message ?? "" } });
}

let poll: Poll | null = null;
/** Reads the status now (the status bar's popover opening). */
export const readMarketImport = () => poll?.read();

/** Follows the status while the server has one. */
export async function detectMarketImport(): Promise<void> {
  poll = polled("/api/market-import", (answer: Answer) => answer?.status === 404 ? null : POLL_MS, map);
  await poll.read();
}
