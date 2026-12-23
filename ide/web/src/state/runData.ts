// The paper run shown (state/shown.ts) as the chart, Details, the Trades window and the toolbar read it,
// worked out once by the shell (useRunDriver): its stream, joined with the earlier runs of its chain
// (model/joined.ts, each with the listing's verdict on it; until they and its own readings are read the run
// shows alone, the chart included: a sealed run's stream may take a minute, #4910), its
// account once its readings or seal arrive (before them every figure would read as zero), what its
// closed trades say, its fills and what moved its equity; what the chart shows of it (Equity, or a contract
// of the run or of its version's backtest), and the version's stretches the chart draws (stretches.ts).
import { useEffect, useMemo } from "react";
import type { PaperRun } from "../lib/paperApi";
import { symbolOf } from "../lib/journal";
import { account, tradeStats, type Account, type TradeStats } from "../model/account";
import { bridge as bridgeOf, closedGross, type Bridge } from "../model/bridge";
import { joined } from "../model/joined";
import { fills as fillsOf, type Fill } from "../model/paper";
import { atom, useAtom } from "./atom";
import { useBacktest } from "./backtest";
import { useEarlier } from "./paperChain";
import { follow, pickedDay, useStream, type Stream } from "./paperStream";
import { followComparison } from "./compare";
import { useShown } from "./shown";
import type { Stretch } from "../model/stretches";
import { useStretches } from "./stretches";
import { paperTab } from "./stage";

type RunData = {
  run: PaperRun; s: Stream | null; a: Account | null; stats: TradeStats | null; fills: readonly Fill[]; bridge: Bridge | null;
  /** What the chart shows: "equity", or a contract of the run or the backtest. */
  view: string;
  /** The contract the Trades window lists: the one picked (or held, below), null for every contract while the chart
   *  shows Equity or shows a contract only because the run has no Equity yet or none was picked. */
  scope: string | null;
  stretches: readonly Stretch[];
};
const runData = atom<RunData | null>(null);
export const useRunData = () => useAtom(runData);

export function useRunDriver(): void {
  const { run, chain, stage } = useShown();
  const tab = useAtom(paperTab);
  const b = useBacktest(), tested = b?.kind === "ready" && b.body.cycles.some((c) => c.symbol === tab);
  // The run's stream follows a contract of the run only: one the backtest alone traded has no paper bars.
  // A paper run opens on a contract: the one the listing says it holds, else (once its state says which) the one it
  // holds, else its first; so a page does not open its first contract's streams only to switch at once (#4910).
  const listed = run?.readings?.held?.positions[0], fallback = stage !== "backtest" && run?.symbols[0]
    ? (listed ? symbolOf(listed.instrument_id) : run.symbols[0]) : "equity";
  const view = tab === "equity" || (tab && tab !== "equity" && (stage === "backtest" ? tested : run?.symbols.includes(tab))) ? tab : fallback;
  const symbol = view !== "equity" && run?.symbols.includes(view) ? view : null, scope = view !== "equity" && tab === view ? view : null;
  useEffect(() => { follow(run?.paper_id ?? null, symbol); }, [run?.paper_id, symbol]);
  useEffect(() => { pickedDay.set(null); }, [run?.paper_id]);
  useEffect(() => { followComparison(run?.state === "sealed" ? run.paper_id : null); }, [run?.paper_id, run?.state]);
  const stream = useStream();
  const before = chain.slice(0, -1), ids = before.map((r) => r.paper_id).join(), verdicts = before.map((r) => r.status).join();
  const earlier = useEarlier(useMemo(() => before, [ids]), symbol);
  const own = stream && stream.paperId === run?.paper_id ? stream : null;
  // Joined once the run's own readings or seal arrive: before them the join would carry no equity at all, the
  // earlier runs' included. Until the earlier runs are read the chart draws the run alone, once it has readings.
  const s = useMemo(() => (own && (own.readings || own.seal) && earlier?.length && own.symbol === symbol
    ? joined(earlier.map((p, k) => ({ ...p, status: before[k]?.status ?? null })), own) : own), [own, earlier, verdicts, symbol]);
  const stretches = useStretches(s && s.symbol === symbol && (!before.length || s.readings || s.seal) ? s : null, symbol);
  // The first view of a run: the contract it holds, once its state says which (else `fallback` above).
  useEffect(() => {
    if (tab !== null || !s?.state) return;
    const held = s.seal ? undefined : s.state.positions[0];
    if (held) paperTab.set(symbolOf(held.instrument_id));
  }, [tab, !!s?.state]);
  const a = useMemo(() => (s && (s.readings || s.seal) ? account(s.lines, s.state, s.readings, s.seal) : null), [s?.lines, s?.state, s?.readings, s?.seal]);
  const stats = useMemo(() => (a && s ? tradeStats(a, s.lines) : null), [a]);
  const fills = useMemo(() => fillsOf(s?.lines ?? []), [s?.lines]);
  const bridge = useMemo(() => (a && s ? bridgeOf(a, closedGross(s.lines)) : null), [a]);
  useEffect(() => { runData.set(run ? { run, s, a, stats, fills, bridge, view, scope, stretches } : null); }, [run, s, a, stats, fills, bridge, view, scope, stretches]);
}
