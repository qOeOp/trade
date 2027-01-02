import { useEffect, useMemo, useState } from "react";
import { ChartSkeleton } from "../charts/ChartSkeleton";
import { TextButton } from "../../ui/TextButton";
import { placeOf } from "../../lib/place";
import { priceDecimals } from "../../lib/bars";
import { fetchMinutes, type FetchedMinutes } from "../../lib/barsApi";
import type { JournalLine } from "../../lib/journal";
import { polled } from "../../lib/polled";
import { liveChart, liveLevel } from "../../model/liveChart";
import type { Held, PriceLine } from "../../model/paper";
import { eventsUnread, liveSnapshot, unwritten } from "../../model/runSnapshot";
import type { LiveRun } from "../../model/liveTrading";
import { CandleChart } from "../charts/CandleChart";

const NONE: never[] = [];
const MINUTE = 60_000;

/** One contract of a live run as the paper chart draws one: its venue's public one-minute candles around the run
 *  and its own native fills as arrows, unnetted, so no position box; its open position and protective stops as
 *  levels. Live keeps no equity series, so there is no equity view; while the run executes the minutes are read
 *  again each minute the page shows. Mounted per run and contract. */
export function LiveChart({ run, symbol }: { run: LiveRun; symbol: string | null }) {
  const [now, setNow] = useState(() => Date.now()), [tries, setTries] = useState(0);
  const plan = useMemo(() => liveChart(run, now, symbol), [run, now, symbol]);
  const [read, setRead] = useState<{ key: string; got: FetchedMinutes } | null>(null);
  // The last window read whole: kept drawn while the next is read, and when a read fails.
  const [drawn, setDrawn] = useState<{ head: string; bars: JournalLine[] } | null>(null);
  const held = useMemo<Held | null>(() => (plan ? liveLevel(run, plan.symbol) : null), [run.heldAlert, run.positions, run.ended, plan?.symbol]);
  const stops = useMemo<PriceLine[]>(() => {
    if (!plan) return NONE;
    return liveSnapshot(run).stops.filter((o) => o.symbol === plan.symbol).map((o) =>
      ({ id: o.key, price: o.trigger!, kind: "stop", label: "SL", side: o.buy ? "BUY" : "SELL", quantity: String(o.qty ?? "") }));
  }, [run.orders, run.positions, plan?.symbol]);
  const key = plan ? `${plan.symbol}:${plan.from}:${plan.to}` : "", head = plan ? `${plan.symbol}:${plan.from}` : "";
  useEffect(() => {
    if (!plan?.running) return;
    return polled(async () => Date.now(), MINUTE, setNow).stop;
  }, [plan?.running]);
  useEffect(() => {
    if (!plan) return;
    let current = true;
    const asked = run.environment ? fetchMinutes(placeOf(run.id).machine!, run.environment, plan.symbol, plan.from, plan.to)
      : Promise.resolve<FetchedMinutes>({ kind: "absent", message: "the run's environment is not known" });
    void asked.then((got) => {
      if (!current) return;
      setRead({ key, got });
      if (got.kind === "bars") setDrawn({ head, bars: got.bars });
    });
    return () => { current = false; };
  }, [key, run.environment, tries]);
  const decimals = useMemo(() => priceDecimals(drawn?.bars ?? NONE), [drawn]);
  if (!plan) return <p className="grid h-full place-items-center px-3 text-dense text-fg-faint">{eventsUnread(run) && !unwritten(run) ? "The run's events cannot be read, so its fills and position cannot be drawn." : "No order or account observation places this run in time yet."}</p>;
  const bars = drawn?.head === head ? drawn.bars : null, failed = read?.key === key && read.got.kind === "absent" ? read.got.message : null;
  if (!bars && !failed) return <div className="h-full px-3"><ChartSkeleton kind="candles" note={`Reading ${plan.symbol} minutes…`} /></div>;
  if (!bars) return <div className="grid h-full place-items-center px-3 text-center text-dense text-fg-faint">
    <p>{plan.symbol} minutes are unavailable here · {failed} <TextButton onClick={() => setTries((n) => n + 1)}>Retry</TextButton></p>
  </div>;
  const note = `Binance public 1m · native fills, no equity series in Live${failed ? ` · last read failed: ${failed}` : ""}`;
  return <CandleChart remembers={`live:${run.id}:${plan.symbol}`} symbol={plan.symbol} bars={bars} lead={null} note={note} stretches={NONE}
    places={Math.max(plan.places, decimals)} size={plan.size} fills={plan.fills} boxes={false} orders={stops} held={held} events={NONE} live={plan.running} ended={run.ended}
    restarts={NONE} openFrom={null} started={null} fit={0} />;
}
