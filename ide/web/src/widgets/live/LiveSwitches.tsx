import { useMemo } from "react";
import { CoinChip, CoinMenu, coinGroups, type Coin } from "../../ui/CoinMenu";
import { Tabs } from "../../ui/Tabs";
import { symbolOf } from "../../lib/journal";
import type { LiveRun } from "../../model/liveTrading";
import { eventsUnread, heldUnknown, ordersUnknown, shownLeg, unwritten } from "../../model/runSnapshot";
import { EquityChart } from "../charts/EquityChart";
import { EquityReading } from "../charts/EquityReading";
import { liveLine, liveReading } from "./liveEquity";

export type LiveView = "equity" | "coins";

/** The live chart's switch, as the paper chart's (ChartSwitches): Equity, reading the run's account and its
 *  return on the budget beside its label, or Coins, holding the
 *  contract `symbol` shown in a capsule with the side it holds; a run on several contracts picks another from
 *  its menu (holding, traded, not traded). */
export function LiveSwitches({ run, view, symbol, onView, onSymbol }: {
  run: LiveRun; view: LiveView; symbol: string | null; onView: (view: LiveView) => void; onSymbol: (symbol: string) => void;
}) {
  const reading = liveReading(run.equity), symbols = run.symbols ?? [];
  const side = (s: string) => { const leg = shownLeg(run, s); return leg ? (leg.held.long ? "LONG" : "SHORT") : null; };
  const warn = (s: string) => (shownLeg(run, s)?.bare ? "No stop" : undefined);
  const coinOf = (s: string): Coin => ({ symbol: s, side: side(s), warn: warn(s) });
  const traded = new Set((run.orders ?? []).filter((o) => o.event_type === "OrderFilled").map((o) => symbolOf(o.instrument_id)));
  // Unread, no contract can be told held, traded or not: one plain list.
  const groups = heldUnknown(run) || ordersUnknown(run) ? [{ title: "Contracts", coins: symbols.map(coinOf) }] : coinGroups(symbols, side, (s) => traded.has(s), warn);
  const after = view !== "coins" || !symbol ? undefined
    : symbols.length > 1 ? <CoinMenu groups={groups} coin={coinOf(symbol)} onPick={onSymbol} /> : <CoinChip coin={coinOf(symbol)} />;
  return <Tabs label="Chart" value={view} onChange={onView} items={[
    { id: "equity", label: reading ? <>Equity<EquityReading equity={reading} /></> : "Equity" },
    { id: "coins", label: "Coins", disabled: !symbol, hint: "No coins", after },
  ]} />;
}

/** The run's account over its minutes (liveEquity.ts); a run whose runtime records
 *  no minute results, or none known yet, says so in its place. */
export function LiveEquity({ run }: { run: LiveRun }) {
  const line = useMemo(() => (run.equity ? liveLine(run.equity) : null), [run.equity]);
  if (!line) return <p className="grid h-full place-items-center px-3 text-center text-dense text-fg-faint">
    {run.equity ? "No minute of this run has a known result yet"
      : eventsUnread(run) ? unwritten(run) ? "This run's events are still being written" : "The run's events cannot be read, so its equity cannot be drawn" : "This run recorded no minute results: its runtime predates them"}
  </p>;
  return <EquityChart line={line} remembers={`live:${run.id}:equity`} />;
}
