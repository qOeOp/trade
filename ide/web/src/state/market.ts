// The Market page's state: whether the page's server has an overview service (`--overview`, ide/overview)
// and reaches it, its last snapshot and the week's headlines (both read every half minute while the page
// shows, and once when it opens) and the picked coin's details (read when it is picked, then with the snapshot), and where the heatmap
// is: the drill-down path, the coin picked, what the tiles' area and colour follow.
import { shared } from "../lib/shared";
import { executionPlane } from "../lib/plane";
import { pageFetch } from "../lib/transport";
import { polled } from "../lib/polled";
import { presence, type Presence } from "../lib/presence";
import type { Color, Path, Size } from "../model/market";
import type { CoinDetail, NewsItem, Snapshot } from "../../../overview/src/contract";
import { atom, useAtom } from "./atom";
import { shell } from "./shell";

const POLL_MS = 30_000;

/** Whether the server has an overview service (lib/presence.ts): "absent" leaves the page without a Market button. */
const overviewService = atom<Presence>("checking");
const snapshot = atom<{ data: Snapshot; read: number } | null>(null);
const marketPath = atom<Path>([]);
export const marketCoin = atom<string | null>(null);
export const marketSize = atom<Size>("marketCap");
export const marketColor = atom<Color>("change24h");
const coinDetail = atom<CoinDetail | null>(null);
const news = atom<NewsItem[] | null>(null);
/** Whether the last read of the headlines failed (the last ones, if any, stay). */
const newsFailed = atom(false);
/** Which headlines the News window shows. */
export const newsKind = atom<"all" | NewsItem["kind"]>("all");

export const useOverviewService = () => useAtom(overviewService);
export const useSnapshot = () => useAtom(snapshot)?.data ?? null;
export const useNews = () => useAtom(news);
export const useNewsFailed = () => useAtom(newsFailed);
export const useMarketView = () => ({ path: useAtom(marketPath), coin: useAtom(marketCoin), size: useAtom(marketSize), color: useAtom(marketColor) });
/** The picked coin's details, once they are the picked coin's. */
export const useCoinDetail = (symbol: string) => { const d = useAtom(coinDetail); return d?.symbol === symbol ? d : null; };

/** Opens a level; picking a coin leaves the level as it is. */
export function openPath(path: Path): void {
  marketPath.set(path);
  marketCoin.set(null);
}

/** Set while the phone's Market tab shows: it draws the snapshot as the desktop's Market page does. */
export const marketTabShown = atom(false);
const onPage = () => shell.get().page === "market" || marketTabShown.get();

async function read(path: string): Promise<Response | null> {
  try { return await pageFetch(path, { cache: "no-store" }); } catch { return null; }
}

const answered = (response: Response | null, up: boolean) => overviewService.set(presence(overviewService.get(), response?.status ?? null, up));

async function readSnapshot(): Promise<void> {
  const response = await read("/api/overview/snapshot");
  const data = response?.ok ? ((await response.json().catch(() => null)) as Snapshot | null) : null;
  answered(response, !!data);
  if (!data) return;
  snapshot.set({ data: shared(snapshot.get()?.data, data), read: Date.now() });
  await Promise.all([readCoin(), readNews()]);
}

/** The week's headlines; a failed read keeps the last ones and says it failed. */
async function readNews(): Promise<void> {
  const response = await read("/api/overview/news");
  const data = response?.ok ? ((await response.json().catch(() => null)) as { items: NewsItem[] } | null) : null;
  newsFailed.set(!data);
  if (data) news.set(data.items);
}

/** The picked coin's details; a failed read keeps the last ones. */
async function readCoin(): Promise<void> {
  const symbol = marketCoin.get();
  if (!symbol) return;
  const response = await read(`/api/overview/coin?symbol=${encodeURIComponent(symbol)}`);
  const data = response?.ok ? ((await response.json().catch(() => null)) as CoinDetail | null) : null;
  if (data && data.symbol === marketCoin.get()) coinDetail.set(data);
}
marketCoin.subscribe(() => void readCoin());

/** The snapshot while the Market page or the phone's Market tab shows, the service's health while not. */
async function follow(): Promise<void> {
  if (onPage()) return readSnapshot();
  const health = await read("/api/overview/health");
  answered(health, !!health?.ok);
}

/** Follows the service while the server has one; an execution-plane Web (lib/plane.ts) has none and is not asked (#4913). */
export async function detectOverview(): Promise<void> {
  if (executionPlane()) return overviewService.set("absent");
  const shown = onPage();
  await polled(follow, () => overviewService.get() === "absent" ? null : POLL_MS).read();
  if (overviewService.get() === "absent") return;
  const stale = () => Date.now() - (snapshot.get()?.read ?? 0) >= POLL_MS;
  const opened = () => { if (onPage() && stale()) void readSnapshot(); };
  shell.subscribe(opened);
  marketTabShown.subscribe(opened);
  // The page or the phone may have opened while the first read (of health, as neither showed) was out: read for
  // them now, not a poll later (#4850). Had one shown, that read was the snapshot's, and a failed one waits for the poll.
  if (!shown) opened();
}
