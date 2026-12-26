import { runName } from "../../lib/paperApi";
import { useEffect, useMemo } from "react";
import { PhonePage } from "../../ui/PhoneBar";
import { PhoneHeading, PhoneTable } from "../../ui/PhoneParts";
import { Side } from "../../ui/Position";
import { HeatLegend } from "../../ui/HeatLegend";
import { HeatTile } from "../../ui/HeatTile";
import { KeyValues } from "../../ui/KeyValues";
import { Skeleton } from "../../ui/Missing";
import { Section } from "../../ui/Section";
import { useNow } from "../../ui/hooks/useNow";
import { useSize } from "../../ui/hooks/useSize";
import { ago, change, funding, price, usd, fixed } from "../../lib/format";
import { level } from "../../model/market";
import type { Coin, Snapshot } from "../../../../overview/src/contract";
import { heldUnknown, liveHeld, paperHeld, type Held } from "../../model/runSnapshot";
import { layout } from "../../model/treemap";
import { ACTIVE } from "../../model/chain";
import { placeOf } from "../../lib/place";
import type { LiveRun } from "../../model/liveTrading";
import { useLiveTrading } from "../../state/liveTrading";
import { marketTabShown, useOverviewService, useSnapshot } from "../../state/market";
import { usePaperRuns } from "../../state/paper";
import { pnlClass } from "../../theme/roles";
import { PhoneTop } from "./PhoneTop";
import { heldAge } from "../../widgets/market/CoinsWindow";

const FIXED = ["BTCUSDT", "ETHUSDT", "SOLUSDT"];
/** `held` null: what the run holds of the contract is not known. */
const liveWhere = (run: LiveRun) => { const { machine } = placeOf(run.id); return machine ? `Live on ${machine}` : "Live"; };
type Yours = { where: string; symbol: string; held: Held | null };

/** The sectors at the All level, one level only: the desktop heatmap's tiles, colour and scale; no drill-down. */
function Sectors({ snapshot }: { snapshot: Snapshot }) {
  const [ref, { width }] = useSize(), height = Math.round(width * 0.8);
  const nodes = useMemo(() => level(snapshot, [], "marketCap", "change24h"), [snapshot]);
  const tiles = useMemo(() => layout(nodes, width, height), [nodes, width, height]);
  const areas = tiles.map((t) => t.width * t.height), frame = { width, height, maxArea: Math.max(...areas, 0), minArea: Math.min(...areas, Infinity) };
  return (
    <div className="px-3 pb-2">
      <div className="pb-2"><HeatLegend color="change24h" /></div>
      <div ref={ref} className="relative w-full" style={{ height }}>
        {tiles.map((t) => <HeatTile key={t.data.name} tile={t} frame={frame} color="change24h" hovered={false} selected={false} opens={false} onPick={() => undefined} />)}
      </div>
    </div>
  );
}

/** The coins in the prices: those the runs going now trade, then BTC, ETH and SOL; a fixed list. */
function coinsOf(snapshot: Snapshot, traded: readonly string[]): Coin[] {
  const wanted = [...new Set([...traded, ...FIXED])];
  return wanted.flatMap((s) => snapshot.coins.find((c) => c.symbol === s) ?? []);
}

/** The Market tab: the desktop Overview card's three rows, the prices of a few contracts with what the runs hold of
 *  them, and the sectors' heatmap. */
export function MarketTab() {
  useEffect(() => { marketTabShown.set(true); return () => marketTabShown.set(false); }, []);
  const service = useOverviewService(), snapshot = useSnapshot(), now = useNow(10_000);
  const live = useLiveTrading().view.runs.filter((r) => !r.ended), paper = (usePaperRuns()?.runs ?? []).filter((r) => ACTIVE.has(r.state));
  const yours = useMemo(() => [
    ...live.flatMap((r) => heldUnknown(r) ? (r.symbols ?? []).map((symbol): Yours => ({ where: liveWhere(r), symbol, held: null }))
      : liveHeld(r).map((held): Yours => ({ where: liveWhere(r), symbol: held.symbol, held }))),
    ...paper.flatMap((r) => paperHeld(r).map((held): Yours => ({ where: `Paper ${runName(r)}`, symbol: held.symbol, held }))),
  ], [live, paper]);
  const traded = [...live.flatMap((r) => r.symbols ?? []), ...paper.flatMap((r) => r.symbols)];
  const updated = snapshot?.sources.quotes?.updated ? Date.parse(snapshot.sources.quotes.updated) : null;
  const g = snapshot?.global;
  return (
    <>
      <PhoneTop title="Market" aside={snapshot && service === "offline" ? <span className="text-misses-fg">{heldAge(snapshot, now)}</span>
        : updated !== null && Number.isFinite(updated) ? `Updated ${ago(updated, now)} ago` : undefined} />
      <PhonePage>
        {!snapshot ? (
          service === "absent" ? <p className="p-4 text-dense text-fg-faint">Market data is not served by this IDE.</p>
          : service === "offline" ? <p className="p-4 text-dense text-fg-faint">Market data offline. This page reconnects on its own.</p>
          : <>
            <div className="px-3 pt-3 text-dense"><Section title="Overview">
              <KeyValues labels="fixed" items={[["Total market cap", <Skeleton key="cap" className="w-24" />], ["BTC dominance", <Skeleton key="btc" className="w-12" />], ["Fear & Greed", <Skeleton key="fg" className="w-20" />]]} />
            </Section></div>
            <PhoneHeading title="Prices" aside="Binance perpetuals" />
            <PhoneTable head={["Coin", "Price", "24h", "Funding"]} rows={FIXED.map((s) => [s.replace(/USDT$/, ""), <Skeleton key={`${s}-p`} className="w-16" />, <Skeleton key={`${s}-c`} className="w-12" />, <Skeleton key={`${s}-f`} className="w-14" />])} />
            <PhoneHeading title="Sectors" aside="24h · by market cap" />
            <div className="grid h-48 grid-cols-3 grid-rows-2 gap-1 px-3 pb-2">
              {[0, 1, 2, 3, 4].map((i) => <div key={i} className={`skeleton rounded-card opacity-45 ${i === 0 ? "col-span-2" : ""}`} />)}
            </div>
          </>
        ) : <>
          {g && <div className="px-3 pt-3 text-dense"><Section title="Overview">
            <KeyValues labels="fixed" items={[
              ["Total market cap", g.marketCap === null ? null : <>{usd(g.marketCap)} <span className={pnlClass(g.marketCapChange24h, 2)}>{change(g.marketCapChange24h)}</span> <span className="text-fg-faint">24h</span></>],
              ["BTC dominance", g.btcShare === null ? null : `${g.btcShare.toFixed(1)}%`],
              ["Fear & Greed", g.fearGreed && <>{g.fearGreed.value} <span className="text-fg-faint">{g.fearGreed.label}</span></>],
            ]} />
          </Section></div>}
          <PhoneHeading title="Prices" aside="Binance perpetuals" />
          <PhoneTable head={["Coin", "Price", "24h", "Funding"]} rows={coinsOf(snapshot, traded).flatMap((c) => {
            const mine = yours.filter((y) => y.symbol === c.symbol);
            const row = [c.base, price(c.price), <span className={pnlClass(c.change24h, 2)}>{change(c.change24h)}</span>, <span className={pnlClass(c.funding == null ? null : c.funding * 100, 4)}>{funding(c.funding)}</span>];
            return mine.length ? [row, [<span className="text-small font-normal text-fg-faint">Yours: {mine.map((y, i) => <span key={i}>{i ? " · " : ""}{y.where} {y.held ? <><Side long={y.held.long} word={y.held.long ? "long" : "short"} /> {fixed(y.held.qty)}</> : "unknown"}</span>)}</span>]] : [row];
          })} />
          <PhoneHeading title="Sectors" aside="24h · by market cap" />
          <Sectors snapshot={snapshot} />
          <p className="px-3 pb-4 text-small text-fg-faint">Prices and funding: Binance · Market cap and categories: CoinGecko. Coins, news and drill-down are on the desktop.</p>
        </>}
      </PhonePage>
    </>
  );
}
