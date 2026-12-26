import { useEffect } from "react";
import { Crashed } from "../../ui/Crashed";
import { PhoneTabs, type PhoneTabItem } from "../../ui/PhoneTabs";
import { runsDot } from "../../model/runSnapshot";
import { useAtom } from "../../state/atom";
import { useLiveTrading } from "../../state/liveTrading";
import { useOverviewService } from "../../state/market";
import { usePaperRuns, usePaperService } from "../../state/paper";
import { follow } from "../../state/paperStream";
import { followReadings } from "../../state/researchReadings";
import { choosePhoneTab, phoneTab, usePhoneRoot, usePhoneRun, type PhoneTab } from "../../state/phone";
import { MachinesDialog } from "../../widgets/machines/MachinesDialog";
import { PaperDialogs } from "../../widgets/paper/PaperDialogs";
import { MarketTab } from "./MarketTab";
import { ResearchTab } from "./ResearchTab";
import { executionPlane } from "../../lib/plane";
import { RunsTab } from "./RunsTab";

const NAMES: Record<PhoneTab, string> = { runs: "Runs", market: "Market", research: "Research" };

/** The phone's window (docs/plans/ide-phone-scope-20261111.zh.md): three tabs, a page at a time to the screen's
 *  edges. Runs: the Live and paper runs going now, each opening its page (a tap on Runs again goes back to the list), and Live's one action, a stop that asks
 *  first, and Run paper…. Market: a glance at prices. Research: each line's readings. The listings carry what a phone shows, but a
 *  paper run's orders: its page follows that run's stream while it is open. The settings menu at the end of each page's bar has the way to the desktop.
 *  A tab whose render throws says so in its own place, as a desktop panel does, and the tab bar keeps working: another tab, or
 *  another run on Runs, draws it again. */
export function PhoneShell() {
  usePhoneRoot();
  const tab = useAtom(phoneTab), run = usePhoneRun(), paper = usePaperService(), overview = useOverviewService(), market = overview === "present" || overview === "offline";
  const dot = runsDot(useLiveTrading().view.runs, usePaperRuns(), paper);
  // The lines' readings, on every tab: their head is what keeps the line index current on a phone, which follows no graph
  // (graphFeed.ts followGraph), and the Paper page names a run's line from it.
  useEffect(() => {
    follow(null, null);
    followReadings(true);
    return () => followReadings(false);
  }, []);
  const items: PhoneTabItem<PhoneTab>[] = [
    { id: "runs", icon: "tool.runs", label: NAMES.runs, dot },
    ...(market ? [{ id: "market" as const, icon: "tool.market" as const, label: NAMES.market, dot: overview === "offline" ? "fail" as const : undefined }] : []),
    // An execution-plane Web (the release host) serves no research: its Run paper… lists the versions to start.
    ...(executionPlane() ? [] : [{ id: "research" as const, icon: "tool.versions" as const, label: NAMES.research }]),
  ];
  const shown = items.some((item) => item.id === tab) ? tab : "runs";
  return (
    <div className="fixed inset-x-0 top-(--page-top) flex h-(--page-h) min-h-0 flex-col overflow-hidden bg-island pl-[env(safe-area-inset-left)] pr-[env(safe-area-inset-right)]">
      <main className="flex min-h-0 flex-1 flex-col">
        <Crashed name={NAMES[shown]} reset={[shown, run?.kind, run?.id]}>
          {shown === "market" ? <MarketTab /> : shown === "research" ? <ResearchTab /> : <RunsTab />}
        </Crashed>
      </main>
      <PhoneTabs items={items} value={shown} onChange={choosePhoneTab} />
      {paper === "present" && <PaperDialogs />}
      {(paper === "present" || paper === "offline") && <MachinesDialog />}
    </div>
  );
}
