import { useMemo, useState, type MouseEvent } from "react";
import { brief, plural } from "../../lib/format";
import { coinsAt, level, into, MORE, type Color, type Node, type Size, type Snapshot } from "../../model/market";
import { layout } from "../../model/treemap";
import { hoverAt, ripple } from "../../model/ripple/layout";
import { heldCount } from "../../model/marketLocal";
import { useMarketLocal } from "../../state/marketLocal";
import { marketCoin, marketColor, marketSize, openPath, useMarketView, useOverviewService, useSnapshot } from "../../state/market";
import { Breadcrumbs, type Crumb } from "../../ui/Breadcrumbs";
import { DropdownChoice } from "../../ui/Dropdown";
import { HeatLegend } from "../../ui/HeatLegend";
import { HeatTile } from "../../ui/HeatTile";
import { Skeleton } from "../../ui/Missing";
import { marketDown } from "./CoinsWindow";
import { TextButton } from "../../ui/TextButton";
import { Empty } from "../../ui/Waiting";
import { useNow } from "../../ui/hooks/useNow";
import { useSize } from "../../ui/hooks/useSize";

const SIZES = [{ value: "marketCap", label: "Market cap" }, { value: "volume24h", label: "Volume 24h" }, { value: "oi", label: "Open interest" }] as const;
const COLORS = [{ value: "change1h", label: "Change 1h" }, { value: "change4h", label: "Change 4h" }, { value: "change24h", label: "Change 24h" },
                { value: "change7d", label: "Change 7d" }, { value: "funding", label: "Funding" }, { value: "oiChange24h", label: "Open interest 24h" }] as const;

/** The path as steps: All, the sector, its sub-sector, then each opened "+N more" by how many coins it holds. */
const crumbs = (path: readonly string[], labels: readonly string[]): Crumb[] => [
  { id: "all", label: "All", onSelect: () => openPath([]) },
  ...path.map((p, i) => ({ id: `${i}:${p}`, label: labels[i] ?? p, onSelect: () => openPath(path.slice(0, i + 1)) })),
];

/** The heatmap of one level, filling its area: tiles laid out by the size metric, the hovered one grown so
 *  its text reads (model/ripple), a group opening its level on a click and a coin becoming the pick. The
 *  pointer's position over the whole map decides the hovered tile (hoverAt), not each tile's own enter and
 *  leave, which a growing tile and its shrinking neighbours would set off back and forth. */
function Heatmap({ nodes, color, path, coin }: { nodes: readonly Node[]; color: Color; path: readonly string[]; coin: string | null }) {
  const [ref, { width, height }] = useSize();
  const [hovered, setHovered] = useState<number | null>(null), held = useMarketLocal()?.held ?? null;
  const tiles = useMemo(() => layout(nodes, width, height), [nodes, width, height]);
  const shown = useMemo(() => (hovered === null ? tiles : ripple(tiles, hovered, width, height)), [tiles, hovered, width, height]);
  const areas = tiles.map((t) => t.width * t.height);
  const frame = { width, height, maxArea: Math.max(...areas, 0), minArea: Math.min(...areas, Infinity) };
  const pick = (n: Node) => { const next = into(path, n); setHovered(null); if (next) openPath(next); else marketCoin.set(n.coins[0]!.symbol); };
  const point = (e: MouseEvent<HTMLDivElement>) => {
    const box = e.currentTarget.getBoundingClientRect(), x = e.clientX - box.left, y = e.clientY - box.top;
    setHovered((h) => hoverAt(tiles, shown, h, x, y));
  };
  return (
    <div ref={ref} className="relative mx-2 mb-2 min-h-0 flex-1" onMouseMove={point} onMouseLeave={() => setHovered(null)}>
      {shown.map((t, i) => (
        <HeatTile key={`${t.data.kind}:${t.data.name}`} tile={t} frame={frame} color={color} hovered={i === hovered}
                  selected={t.data.kind === "coin" && t.data.coins[0]?.symbol === coin} onPick={() => pick(t.data)}
                  local={heldCount(held, t.data.coins.map((c) => c.symbol))} />
      ))}
    </div>
  );
}

/** What a page drawing a held snapshot says while the overview service is offline: that, and how old the snapshot's prices are. */
export function heldAge(snapshot: Snapshot | null, now: number): string {
  const updated = snapshot?.sources.quotes?.updated ? Date.parse(snapshot.sources.quotes.updated) : NaN;
  return Number.isFinite(updated) ? `Offline · prices from ${brief(now - updated)} ago` : "Offline · last prices held";
}

/** The Market page, in the editor's island: the whole perpetual market as a heatmap one level at a time,
 *  All showing the sectors, a sector its sub-sectors or coins, a sub-sector its coins (the unreadable
 *  tail folded into "+N more"). The island's
 *  header has the path (and, while the service is offline, how old the held prices are), what the tiles' area and colour follow, and the colour scale; its foot names the
 *  sources, as CoinGecko asks. */
const TILES = ["col-span-2 row-span-2", "col-span-1 row-span-2", "col-span-1 row-span-1", "col-span-1 row-span-1",
  "col-span-1 row-span-1", "col-span-1 row-span-1", "col-span-2 row-span-1"] as const;

export function MarketPage() {
  const service = useOverviewService(), snapshot = useSnapshot();
  const { path, coin, size, color } = useMarketView();
  const nodes = useMemo(() => (snapshot ? level(snapshot, path, size, color) : []), [snapshot, path, size, color]);
  const labels = useMemo(() => path.map((p, i) => (p === MORE && snapshot ? level(snapshot, path.slice(0, i), size, color).at(-1)?.name ?? "More" : p)),
                         [snapshot, path, size, color]);
  const count = useMemo(() => (snapshot ? coinsAt(snapshot, path, size).length : 0), [snapshot, path, size]);
  const down = marketDown(service), now = useNow(10_000);
  if (down && (service === "absent" || !snapshot)) return <Empty title={down} />;
  const held = service === "offline" ? heldAge(snapshot, now) : null;
  return (
    <div className="flex h-full min-h-0 flex-col">
      {/* The island's 12px inset less a breadcrumb's own 8px padding, so the first crumb's text sits on the inset. */}
      <div className="flex h-(--header-h) shrink-0 items-center gap-x-3 pr-3 pl-1 text-dense">
        <Breadcrumbs items={crumbs(path, labels)} />
        {held !== null && <span className="shrink-0 whitespace-nowrap text-misses-fg">{held}</span>}
        <span className="shrink-0 whitespace-nowrap text-fg-faint">{snapshot ? `${plural(nodes.length, path.length ? "tile" : "sector")} · ${plural(count, "contract")}` : <Skeleton className="w-28" />}</span>
        <span className="ml-auto flex items-center gap-3">
          <DropdownChoice<Size> name="Size" label="Tile size" options={SIZES} value={size} onChange={marketSize.set} />
          <DropdownChoice<Color> name="Colour" label="Tile colour" options={COLORS} value={color} onChange={marketColor.set} />
          <HeatLegend color={color} />
        </span>
      </div>
      {!snapshot ? (
        <div aria-label="Loading market heatmap" className="mx-2 mb-2 grid min-h-0 flex-1 grid-cols-4 grid-rows-3 gap-1">
          {TILES.map((cls, i) => <div key={i} className={`skeleton rounded-card opacity-45 ${cls}`} />)}
        </div>
      ) : nodes.length ? <Heatmap nodes={nodes} color={color} path={path} coin={coin} />
        : path.length ? <Empty title={`The ${labels.at(-1)} ${path.length === 1 ? "sector" : "group"} is not in this snapshot`}><TextButton onClick={() => openPath([])}>Back to All</TextButton></Empty>
        : <Empty title="No coins in this snapshot">The overview service read no perpetual contracts; it reads again every 30 seconds.</Empty>}
      <p className="shrink-0 px-3 pb-1.5 text-right text-small text-fg-faint">Prices, open interest and funding: Binance · Other exchanges: Bybit, OKX, Bitget, Gate, Hyperliquid · Market cap and categories: CoinGecko</p>
    </div>
  );
}
