import type { ReactNode } from "react";
import { useNow } from "../../ui/hooks/useNow";
import { PopoverWidget } from "../../ui/Dropdown";
import { ActionButton } from "../../ui/ActionGroup";
import { RunMenuList } from "../../widgets/runs/RunMenuList";
import { placeOf } from "../../lib/place";
import { openLiveCredentials } from "../../state/liveWorkspace";
import { useLiveTrading } from "../../state/liveTrading";
import { DeleteButton, health, RunButton, RunMenu, StartButton } from "../../widgets/runs/RunTile";
import { MachineBadge } from "../../widgets/machines/MachineBadge";
import { Tip } from "../../ui/Tip";
import { runKey } from "../../lib/paperApi";
import { usePaperRuns, usePaperService, useRunService } from "../../state/paper";
import { useStream } from "../../state/paperStream";
import { useShown } from "../../state/shown";
import { alarming, RunHealth, runOrder } from "../../widgets/paper/RunPicker";

/** Runs' shared picker follows the selected stage, with Paper's health beside it. Paper's account
 *  readings are on its chart's Equity switch; each stage's actions are in the main toolbar's action group (useRunActions). A global
 *  Paper warning is explicitly labelled as an alert outside that stage. */
export function RunsWidget() {
  const own = usePaperService();
  const listing = usePaperRuns();
  const { version, run, liveRun, stage, trial } = useShown();
  const live = useLiveTrading();
  const stream = useStream();
  const now = useNow();
  const runs = listing?.runs ?? [], order = runOrder(runs, now);
  const alarm = order.find((r) => r !== run && alarming(r, now)), trouble = alarm && health(alarm, now);
  const s = run && stream?.key === runKey(run) ? stream : null;
  const [name = "", revision] = (run?.candidate ?? "").split("@");
  const widget = (
    <div className="flex min-w-0 shrink items-center">
      <PopoverWidget label={`Runs: ${order.length} paper · ${live.view.runs.length} live${trouble ? ` · Paper · ${alarm.candidate ?? ""} · ${trouble.text}` : ""}`} trigger={
        <span className="flex min-w-0 items-center gap-2">
          {stage === "live" ? <><span className="truncate text-dense"><span className="font-semibold">Live</span><span className="ml-2 text-fg-muted">{liveRun?.candidate ?? "No run selected"}</span></span><MachineBadge name={liveRun && placeOf(liveRun.id).machine} silent={liveRun?.silent} /></> : stage === "backtest" ? <span className="truncate text-dense"><span className="font-semibold">Backtest</span><span className="ml-2 text-fg-muted">{version ?? "No version selected"}{trial && ` · trial ${trial.trial_id}`}</span></span> : run ? <span className="flex min-w-0 font-mono"><span className="truncate font-semibold">{name}</span><span className="mr-2 shrink-0 text-fg-faint">@{revision}</span><MachineBadge name={run.machine} /></span>
            : <span className="truncate text-dense text-fg-faint">Select a run</span>}
          {trouble && <Tip content={`Paper · ${alarm.candidate ?? ""} · ${trouble.text}`} side="bottom">
            <span className="flex shrink-0 items-center gap-1 text-small text-fg-faint"><i aria-hidden="true" className={`size-2 shrink-0 rounded-full border-[1.5px] ${trouble.tone === "fail" ? "border-fail" : "border-misses"}`} />{stage !== "paper" && <span>Paper alert</span>}</span>
          </Tip>}
        </span>}>
        {(close) => <RunMenuList close={close} />}
      </PopoverWidget>
    </div>
  );
  if (stage !== "paper") return widget;
  if (own !== "present" && !run?.machine) return <>{widget}{own === "offline" && <span className="ml-2 truncate text-dense text-fail-fg">Paper not answering</span>}</>;
  if (!run) return widget;
  return (
    <>
      <RunMenu run={run}>{widget}</RunMenu>
      <div className="ml-3 flex h-(--frame-control) min-w-0 shrink-[100] flex-wrap content-start overflow-hidden whitespace-nowrap text-dense text-fg-muted">
        <span className="inline-flex h-(--frame-control) shrink-0 items-center"><RunHealth run={run} now={now} failures={s?.failures ?? null} /></span>
      </div>
    </>
  );
}

/** Stage-specific actions share the main toolbar's one ActionGroup. A remembered Paper run never
 *  contributes controls to Backtest or Live; a Backtest without Paper keeps its explicit Run paper. A new
 *  live run starts from the Live stage's canvas (its launch page, or New run over a shown run) or the command
 *  palette, not from here. */
export function useRunActions(): ReactNode {
  const { version, run, stage } = useShown(), own = usePaperService(), service = useRunService(run);
  if (stage === "live") return <ActionButton icon="settings" onClick={openLiveCredentials}>Settings</ActionButton>;
  return service !== "present" ? null : stage === "paper" && run ? <><RunButton run={run} /><DeleteButton run={run} /></>
    : !run && version && own === "present" ? <StartButton candidate={version} /> : null;
}
