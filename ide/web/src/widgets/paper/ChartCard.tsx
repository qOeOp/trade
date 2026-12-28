import { useMemo, useState } from "react";
import { runKey, type PaperRun } from "../../lib/paperApi";
import { priceDecimals } from "../../lib/bars";
import { precisions, symbolOf } from "../../lib/journal";
import type { Account } from "../../model/account";
import { chartHistory } from "../../model/stage";
import { cyclesHeld } from "../../model/backtest";
import { heldSides, type Leaning } from "../../model/held";
import { heldOf, priceLines, restartsOf, spans as spansOf, warmupAt, type Fill, type Restart } from "../../model/paper";
import { backtestNote, type Loaded } from "../../state/backtest";
import { barsNote, useBacktestBars, useBuyAndHold } from "../../state/backtestBars";
import type { Stretch } from "../../model/stretches";
import { leadOf } from "../charts/backtestCandles";
import { eventsOf } from "../charts/candleEvents";
import { TextButton } from "../../ui/TextButton";
import { tradesTab, type Stream } from "../../state/paperStream";
import { useAtom } from "../../state/atom";
import { useComparison } from "../../state/compare";
import { CandleChart } from "../charts/CandleChart";
import { ChartSkeleton } from "../charts/ChartSkeleton";
import { ChartSwitches } from "../charts/ChartSwitches";
import { EquityChart } from "../charts/EquityChart";
import { Observation } from "./Observation";
import { continuous, stretchName } from "../charts/equityStretches";

/** The chart card follows the selected stage: the backtest's equity, daily bars and cycles, or the
 *  paper account's equity, candles and fills. Contracts come from that stage only. The switches above
 *  it pick the stage and what it draws (ChartSwitches); a contract holding a paper position offers "Fit
 *  position". The charts keep their view per stage, version, contract and stretches, and show
 *  only once what they draw is read (the paper chain, backtest, or a contract's daily bars), a
 *  line typing itself out in their place meanwhile, so a switch never shows an empty chart that then fills. */
export function ChartCard({ version, run, view, s, a, fills, stretches: history, trial, backtest, testing, paper }: {
  version: string | null; run: PaperRun | null; view: string; s: Stream | null; a: Account | null; fills: readonly Fill[]; stretches: readonly Stretch[];
  trial: number | null; backtest: Loaded | null; testing: boolean;
  /** What the legend says of the paper runs when there are none to draw. */
  paper: string | null;
}) {
  const [fit, setFit] = useState(0);
  const live = !testing && s?.state && !s.seal ? s.state : null;
  const equity = view === "equity", symbol = equity ? "" : view;
  const mine = useMemo(() => testing ? [] : fills.filter((f) => f.symbol === symbol), [fills, symbol, testing]);
  // The shown chain's restarts (model/joined.ts), the same while the chain is.
  const joins = useMemo(() => JSON.stringify(restartsOf(s?.lines ?? [])), [s?.lines]);
  const restarts = useMemo<Restart[]>(() => JSON.parse(joins), [joins]);
  const { stretches, backtest: ready } = useMemo(() => chartHistory(testing ? "backtest" : "paper", history, backtest?.kind === "ready" ? backtest.body : null), [testing, history, backtest]);
  const drawn = ready?.starting != null ? ready : null;
  const ours = !testing && !equity && (run?.symbols.includes(symbol) ?? false), market = ready?.market ?? null;
  const daily = useBacktestBars(ready && !equity ? symbol : "", ready, market);
  const lead = useMemo(() => (ready && !equity && trial !== null ? leadOf(ready, trial, symbol, daily, testing) : null), [ready, equity, trial, symbol, daily, testing]);
  const said = equity || !ready ? backtestNote(backtest, trial ?? 0) : lead ? barsNote(daily) : "Not traded in backtest";
  const note = [!testing || trial === null ? null : said, paper].filter(Boolean).join(" · ") || null;
  // The shown run's stretch, read once it holds equity or its stream has sent its first batch.
  const shown = !testing && run ? stretches.find((x) => x.chain.some((r) => runKey(r) === runKey(run))) : undefined;
  // A contract whose own stream has not sent its first batch whole (another contract of the run picked: its lines and
  // readings carry over, its bars come with that batch, which a long journal sends only after reading it whole) is
  // being read, not waiting for its first bar, and never drawn in part (#4654).
  const asking = ours && (s?.symbol !== symbol || !s.answered);
  const reading = !testing && run && (!shown || (!shown.piece.readings?.equity.length && !s?.loaded)) ? "Reading the paper runs…"
    : asking ? `Reading the ${symbol} bars…`
    : testing && trial !== null && backtest?.kind === "reading" ? backtestNote(backtest, trial) : daily?.kind === "reading" ? barsNote(daily) : null;
  // The backtest's buy and hold: the closes of the contracts its cycles traded, read while its equity is shown.
  const contracts = useMemo(() => [...new Set(drawn?.cycles.map((c) => c.symbol))].sort(), [drawn]);
  const { closes: holdCloses, note: holdNote } = useBuyAndHold(testing && equity ? contracts : [], drawn, market);
  const line = useMemo(() => continuous(equity ? stretches : [], true, drawn, testing, holdCloses), [stretches, equity, drawn, testing, holdCloses]);
  const remembers = `${testing ? "backtest" : "paper"}:${version ?? ""}:${symbol}:${(drawn && equity) || lead ? `trial ${trial},` : ""}${stretches.map((x) => runKey(x.chain[0]!)).join()}`;
  // The contract's candles over every stretch, and the offline stretches inside each chain.
  const bars = useMemo(() => (ours ? stretches.flatMap((x) => x.piece.bars) : []), [ours, stretches]);
  const breaks = useMemo<Restart[]>(() => stretches.flatMap((x) => {
    const seams = restartsOf(x.piece.lines), at = x.piece.seal?.stopped_ns;
    return at == null ? seams : [...seams, { from: at / 1e6, to: at / 1e6, gap: "offline" as const, lead: "Run ended", resumed: "" }];
  }), [stretches]);
  const parts = useMemo(() => [...(lead ? [lead.span] : []), ...(ours ? stretches : []).flatMap(({ chain, piece: { bars: own }, selected, run: r }) => (own.length
    ? [{ label: stretchName(chain), run: r, selected, from: Number(own[0]!.ts_event) / 1e9, to: Number(own.at(-1)!.ts_event) / 1e9 }] : []))], [lead, ours, stretches]);
  const spans = useMemo(() => spansOf(fills, symbol, restarts), [fills, symbol, restarts]);
  const orders = useMemo(() => priceLines(live?.orders ?? [], symbol), [live, symbol]);
  const held = useMemo(() => heldOf(live?.positions ?? [], symbol), [live, symbol]);
  const digits = useMemo(() => precisions(s?.lines ?? []), [s?.lines]);
  const events = useMemo(() => (ours ? eventsOf(s?.lines ?? [], symbol) : []), [s?.lines, symbol, ours]);
  const sides = new Map((live?.positions ?? []).map((p) => [symbolOf(p.instrument_id), Number(p.signed_qty) > 0]));
  const traded = new Set([...fills.map((f) => f.symbol), ...(ready?.cycles.map((c) => c.symbol) ?? [])]);
  const symbols = testing ? [...new Set(ready?.cycles.map((c) => c.symbol))].sort() : [...(run?.symbols ?? [])].sort();
  const of = digits.get(symbol) ?? { price: -1, size: -1 };
  // The contract's price decimals: its orders', the newest bar's and the backtest's daily bars', whichever there are.
  const price = useMemo(() => Math.max(of.price, priceDecimals(bars.slice(-1)), priceDecimals(lead?.candles ?? [])), [of.price, bars, lead]);
  const startedNs = run?.seal?.started_ns ?? run?.readings?.started_ns ?? null;
  // A run is listed as unsealed before its container is made too, when it is starting (paper/runs.py listing).
  const ended = run !== null && (run.state === "ended" || run.state === "sealed" || (run.state === "unsealed" && startedNs !== null));
  // While an unsealed run waits for its warm-up (before it writes any state), the empty charts say when it starts.
  const warmup = useMemo(() => { const at = !testing && s && !s.seal ? warmupAt(s.lines) : null; return at !== null && at > Date.now() ? at : null; }, [testing, s?.seal, s?.lines]);
  // The replay's equity shows while the Trades window shows the comparison it belongs to.
  const r = useComparison(), comparing = useAtom(tradesTab) === "compare";
  const replay = useMemo(() => (!testing && comparing && run && r?.key === runKey(run) && r.result ? r.result.equity.replay.map(([ns, v]) => [ns, Number(v)] as [number, number]) : null), [testing, r, run, comparing]);
  const openFrom = spans.find(([, to]) => to === null)?.[0] ?? null;
  // The equity chart's closes and the stretches any contract held a position and which way, in seconds: the shown
  // stretch's, the backtest's cycles (its closes the closed ones) or the paper run's fills.
  const trades = testing ? drawn?.account?.trades : a?.trades;
  const closes = useMemo(() => (trades ?? []).map((t) => ({ id: t.id, time: t.closed / 1000, pnl: t.pnl ?? 0 })), [trades]);
  const holding = useMemo(() => (testing ? cyclesHeld(drawn?.cycles ?? []) : a?.start == null ? [] : heldSides(fills, a.start, a.end, restarts))
    .map(([x, y, long]): Leaning => [x / 1000, y / 1000, long]), [testing, drawn, fills, a?.start, a?.end, restarts]);

  return (
    <section aria-label="Chart" className="flex min-h-0 min-w-0 flex-col rounded-island bg-island">
      {/* Wraps whenever the switches do not fit: the Equity switch carries the run's equity and return. */}
      <div className="flex min-h-(--header-h) shrink-0 flex-wrap items-center gap-x-3 gap-y-1 px-3 py-1 @max-md/page:gap-x-2">
        <ChartSwitches testing={testing} backtest={trial !== null} paper={run !== null} loose={version === null ? run : null} view={view} symbols={symbols} sides={sides} traded={traded} />
        <span className={`ml-auto flex items-center gap-2 ${equity ? "hidden" : !held ? "invisible @max-md/page:hidden" : ""}`}>
          <TextButton size="form" className={`whitespace-nowrap px-2 text-dense ${held ? "" : "invisible"}`} onClick={() => setFit(fit + 1)}>Fit<span className="@max-[1120px]/page:hidden"> position</span></TextButton>
        </span>
      </div>
      {/* A drawn equity chart ends its readout row with the short facts. */}
      {!testing && run && s && <Observation run={run} s={s} part={equity && !reading ? "sentences" : undefined} />}
      <div className="mb-1 ml-3 mr-1 min-h-0 flex-1">
        {/* Until the shown run is read; its chain's earlier runs join it once they are (state/runData.ts). */}
        {reading ? <ChartSkeleton kind={equity ? "equity" : "candles"} note={reading} />
          : equity ? (
          <EquityChart key={remembers} line={line} remembers={remembers} replay={replay} closes={closes} held={holding} warmup={warmup} basketNote={testing ? drawn?.basketNote ?? null : null} holdNote={holdNote}
                       aside={(note || (!testing && run && s)) && <>{note && <span title={note}>{note}</span>}{!testing && run && s && <Observation run={run} s={s} part="facts" />}</>} />
        ) : (
          <CandleChart key={remembers} remembers={remembers} symbol={symbol} bars={bars} lead={lead} note={note} stretches={parts}
                       places={price < 0 ? 2 : price} size={of.size} fills={mine} orders={orders} held={held} events={events} live={live !== null} ended={ended} restarts={breaks} openFrom={openFrom}
                       started={startedNs === null ? null : startedNs / 1e6} warmup={warmup} fit={fit} />
        )}
      </div>
    </section>
  );
}
