import { runKey } from "../../lib/paperApi";
import { DAY_MS } from "../../lib/time";
import type { Candidate } from "../../model/types";
import { ANNUAL_DAYS, annualized, type Account, type TradeStats } from "../../model/account";
import { useBacktest } from "../../state/backtest";
import { useRunData } from "../../state/runData";
import { useOnRunsPage } from "../../state/shell";
import { useShown } from "../../state/shown";
import { useStageReading } from "../../state/stageReading";
import { lastRun, stageName } from "../../model/stage";
import { Eased } from "../../ui/Eased";
import { Board, type Facts } from "./ReadingsBoard";


// What a max drawdown is measured on: a sealed run's equity marked at bar closes, a paper run's minute snapshots.
const SEALED = "Measured on mark-to-market equity at bar closes", MINUTES = "Measured on the account's minute snapshots";

type Values = { annual: number | null | undefined; short?: number; maxDrawdown: number | null | undefined; sharpe: number | null | undefined; winRate: number | null | undefined; plans?: true; reading?: boolean };

/** Every reading of one stage in one card, judged against nothing: its max drawdown, its return (never
 *  annualized) and its annual return, then its ratios, its trades in USDT and its time in the market. On the
 *  Runs page (`full`) every reading keeps its place before its report or account (`a`, `stats`) is read,
 *  a pulsing placeholder standing for each figure while `stale` or `of.reading`. `ended`: the drawdown is
 *  read at the end of what was run (a backtest's window), not when last seen. */
function Readout({ of, basis, full = false, a: held = null, stats: t = null, stale = false, ended = false }: {
  of: Values; basis: string; full?: boolean; a?: Account | null; stats?: TradeStats | null; stale?: boolean; ended?: boolean;
}) {
  const fresh = stale ? null : held, freshStats = stale ? null : t;
  const facts: Facts = {
    basis, mdd: of.maxDrawdown, annual: of.annual, short: of.short, sharpe: of.sharpe,
    winRate: of.winRate, plans: of.plans, reading: of.reading,
    account: held || full ? { ret: fresh?.ret,
                              dd: !fresh ? null : fresh.drawdown ?? "stop", ended, stale } : undefined,
    stats: t || full ? { pf: freshStats?.profitFactor, avgWin: freshStats?.avgWin, avgLoss: freshStats?.avgLoss, perTrade: freshStats?.perTrade, hold: freshStats?.hold,
                         inMarket: freshStats?.inMarket, streak: freshStats?.streak, stale } : undefined,
  };
  return <Board f={facts} />;
}

const Name = ({ children }: { children: string | null }) => <p className="mb-1 text-small text-fg-faint">{children}</p>;

/** The readings in the selected version's card: on the graph page its backtest's (the Runs page's, unnamed),
 *  named, or its last research run's for a version not shown there; on the Runs page the stage the page shows
 *  (state/shown.ts), named above them, with its own figures: the backtest's research run and, once its
 *  report is read, its account and trades, or the paper run's (its annual return once it has run 30 days;
 *  no Sharpe). */
export function Readings({ c, loading = false }: { c: Candidate; loading?: boolean }) {
  const runs = useOnRunsPage(), { version, trial } = useShown();
  if (runs) return <StageReadings loading={loading} />;
  if (loading) return <Readout of={{ annual: null, maxDrawdown: null, sharpe: null, winRate: null, plans: true, reading: true }} basis={SEALED} full stale ended />;
  if (version === c.id && trial) return <><Name>{stageName("backtest", trial, null)}</Name><Tested /></>;
  const t = lastRun(c);
  return <Readout of={{ annual: t?.annual_return, maxDrawdown: t?.max_drawdown, sharpe: t?.sharpe, winRate: t?.plan_win_rate, plans: true }} basis={SEALED} />;
}

/** The shown backtest's readings: its research run's figures and, once its report is read, its account and trades. */
function Tested() {
  const { stage, trial } = useShown(), backtest = useBacktest(), runs = useOnRunsPage(), testing = stage === "backtest" || !runs;
  const ready = testing && backtest?.kind === "ready" && backtest.body.account ? { a: backtest.body.account, stats: backtest.body.stats } : null;
  const reading = testing && backtest?.kind === "reading";
  return <Eased>
    <Readout of={{ annual: trial?.annual_return, maxDrawdown: trial?.max_drawdown, sharpe: trial?.sharpe, winRate: trial?.plan_win_rate, plans: true }}
             basis={SEALED} full a={ready?.a} stats={ready?.stats} stale={reading} ended />
  </Eased>;
}

function StageReadings({ loading = false }: { loading?: boolean }) {
  const { stage, run, name } = useShown(), data = useRunData(), reading = useStageReading();
  if (stage === "backtest") return <><Name>{name}</Name><Tested /></>;
  if (stage !== "paper") {
    return loading ? <Readout of={{ annual: null, maxDrawdown: null, sharpe: null, winRate: null, reading: true }} basis={MINUTES} full stale /> : null;
  }
  const a = data && run && runKey(data.run) === runKey(run) ? data.a : null, stats = a ? data!.stats : null;
  const days = a?.start == null ? 0 : (a.end - a.start) / DAY_MS;
  const annual = annualized(a?.ret, days);
  return (
    <>
      <Name>{name}</Name>
      <Readout of={{ annual, short: a?.start != null && days < ANNUAL_DAYS ? days : undefined, maxDrawdown: a?.maxDrawdown ?? null, sharpe: null, winRate: stats?.winRate ?? null, reading }}
               basis={MINUTES} full a={a} stats={stats} stale={reading} />
    </>
  );
}
