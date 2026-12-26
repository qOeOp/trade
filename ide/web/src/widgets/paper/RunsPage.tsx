import { runKey } from "../../lib/paperApi";
import type { ReactNode } from "react";
import { backtestNote, useBacktest } from "../../state/backtest";
import { runService, usePaperService } from "../../state/paper";
import { useAtom } from "../../state/atom";
import { useRunData } from "../../state/runData";
import { paperTab } from "../../state/stage";
import { useShown } from "../../state/shown";
import { Crashed } from "../../ui/Crashed";
import { Skeleton } from "../../ui/Missing";
import { ChartSkeleton } from "../charts/ChartSkeleton";
import { ChartCard } from "./ChartCard";
import { useWidget } from "../../model/view";
import type { DetailWidget } from "../../model/types";
import { LiveRunCanvas } from "../live/LiveRunCanvas";
import { RunStages } from "../runs/RunStages";
import { executionPlane } from "../../lib/plane";

// The page's one line when there is no chart to draw, or a chart skeleton while it is being read. With a version
// selected its stage tabs head it where the chart's sit, so Live can be chosen before a chart is read, or without one;
// while it is read, the outline of its Equity and Coins tabs follows them. `busy`: the chart being read.
function Empty({ children, busy = null, stages = null }: { children: ReactNode; busy?: "equity" | "candles" | null; stages?: ReactNode }) {
  const said = typeof children === "string" ? children : null;
  const body = busy ? <ChartSkeleton kind={busy} note={said} /> : <div className="grid h-full place-items-center">{said === null ? children : <p className="text-dense text-fg-faint">{said}</p>}</div>;
  if (!stages) return busy ? <section aria-label="Chart" className="flex h-full min-h-0 min-w-0 flex-col rounded-island bg-island px-3 py-2">{body}</section> : body;
  return <section aria-label="Chart" className="@container/page flex h-full min-h-0 min-w-0 flex-col rounded-island bg-island">
    <div className="flex min-h-(--header-h) shrink-0 items-center px-3 py-1"><span className="-ml-2">{stages}</span>{busy && <span aria-hidden="true" className="ml-6 flex items-center gap-4"><Skeleton className="w-12" /><Skeleton className="w-10" /></span>}</div>
    <div className="mb-1 ml-3 mr-1 min-h-0 flex-1">{body}</div>
  </section>;
}

/** What the page says while the page's server has a daemon that does not answer: the runs are not gone,
 *  and nothing is asked of the user, who may have no shell on the machine; the deployment restarts it. */
function Offline() {
  return (
    <div className="max-w-md p-6 text-center text-dense">
      <p className="font-semibold text-fg">Paper not answering</p>
      <p className="mt-2 text-balance text-fg-muted">The Paper daemon, its database or Docker does not answer, so the runs' states are not known now. A run that ends meanwhile is sealed once they answer, and this page reconnects on its own.</p>
    </div>
  );
}

/** The Runs page, in the editor's island: the selected version's chart (state/shown.ts), its paper run
 *  picked in the main toolbar. The chart picks what the Trades window follows: a contract, or Equity
 *  for all of them; until the user picks, it opens on a contract holding a position, else on the run's
 *  first contract.
 *  A version with no paper run shows its backtest alone, on Equity or a contract it traded. Details and
 *  the Trades window describe the stage shown. */
export function RunsPage() {
  const { version, trial, run: listed, stage, liveRun } = useShown(), service = runService(listed, usePaperService()), backtest = useBacktest();
  const data = useRunData(), tab = useAtom(paperTab);
  const versions = !!useWidget<DetailWidget>("candidate-detail")?.items.length;

  const card = { version, trial: trial?.trial_id ?? null, backtest, testing: stage === "backtest" };
  if (stage === "live") return <Crashed name="Live" reset={[version, liveRun?.id]}><LiveRunCanvas /></Crashed>;
  // The stage tabs stay while Paper does not answer: a backtest is read from the ledger, without the run's last facts.
  // A machine that stops answering leaves its run as this page read it; one not read yet says why.
  const away = listed?.machine && service === "offline" && !(data && runKey(data.run) === runKey(listed) && data.s?.loaded);
  const offline = service === "offline" && !listed?.machine, run = offline ? null : listed;
  const stages = version === null ? null : <RunStages backtest={trial !== null} paper={listed !== null} />;
  if (offline && stage !== "backtest") return <Empty stages={stages}><Offline /></Empty>;
  if (away && stage !== "backtest") return <Empty stages={stages}>{`${listed.machine} is not answering. This run shows once it does.`}</Empty>;
  // The chart to come, as state/runData.ts picks it: a backtest shows Equity until it is read, a paper run opens on a contract.
  const coming = stage === "backtest" || tab === "equity" ? "equity" : "candles";
  if (!run || !data || runKey(data.run) !== runKey(run)) {
    // Said here only: the Trades window, on the same page, shows no paper run without saying why.
    const paper = service === "absent" ? "Paper runs are not served by this IDE" : offline ? "Paper not answering" : null;
    const pick = executionPlane() ? "Pick a version or a run in the toolbar" : versions ? "Pick a version in the lineage, or a run in the toolbar" : "No versions to show";
    if (version === null) return <Empty>{[pick, paper].filter(Boolean).join(" · ")}</Empty>;
    if (run) return <Empty busy={coming} stages={stages}>Reading the paper runs…</Empty>;
    // A version with no paper run says nothing of it: the toolbar's ▶ already offers one.
    if (!trial) return <Empty busy={service === "checking" ? coming : null} stages={stages}>{service === "checking" ? "Reading the paper runs…" : paper ?? "Nothing to draw: no research run and no paper run"}</Empty>;
    if (backtest?.kind !== "ready" || backtest.body.starting === null) return <Empty busy={backtest?.kind === "reading" ? coming : null} stages={stages}>{[backtestNote(backtest, trial.trial_id), paper].filter(Boolean).join(" · ")}</Empty>;
    return (
      <div className="@container/page grid h-full min-h-0">
        <ChartCard {...card} run={listed} view={backtest.body.cycles.some((c) => c.symbol === tab) ? tab! : "equity"} s={null} a={null} fills={[]} stretches={[]} paper={paper} />
      </div>
    );
  }
  return (
    <div className="@container/page grid h-full min-h-0">
      <ChartCard {...card} run={run} view={data.view} s={data.s} a={data.a} fills={data.fills} stretches={data.stretches} paper={null} />
    </div>
  );
}
