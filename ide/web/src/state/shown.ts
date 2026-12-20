// The selected version's stage and paper run as the Runs page, Details, the Trades window, the toolbar
// and the status bar read them: worked out from the view, the runs listed and what was picked
// (state/stage.ts), so each reads the same answer.
import { useMemo } from "react";
import { resolveRunSelection, type Shown } from "../model/runSelection";
import type { DetailWidget } from "../model/types";
import { useWidget } from "../model/view";
import { useAtom } from "./atom";
import { paperRuns } from "./paper";
import { useLiveTrading } from "./liveTrading";
import { useSelection } from "./selection";
import { choiceOf, choices } from "./stage";

export function useShown(): Shown {
  const detail = useWidget<DetailWidget>("candidate-detail");
  const version = useSelection();
  const listing = useAtom(paperRuns);
  const live = useLiveTrading().view.runs;
  const choice = choiceOf(useAtom(choices), version);
  return useMemo(() => {
    const runs = listing?.runs ?? [];
    const trials = (version && detail?.items.find((c) => c.id === version)?.trials) || [];
    return resolveRunSelection({ version, runs, trials, live, choice });
  }, [detail, version, listing, live, choice.run, choice.liveRun, choice.stage, choice.trial]);
}
