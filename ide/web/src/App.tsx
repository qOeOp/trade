import { Tooltip } from "radix-ui";
import { FirstRun } from "./widgets/FirstRun";
import type { View } from "./model/types";
import { NO_VIEW, ViewProvider } from "./model/view";
import { useAtom } from "./state/atom";
import { firstRun } from "./state/firstRun";
import { Shell } from "./shell/Shell";
import { MissingVersion } from "./widgets/MissingVersion";
import { PaperRefusal } from "./widgets/paper/PaperRefusal";
import { LiveDialogs } from "./widgets/live/LiveDialogs";
import { LedgerPages } from "./widgets/ledger/LedgerPages";
import { UnresolvedRuns } from "./widgets/live/UnresolvedRuns";

/** Providers only: the view model for everyone (null until there is one, when the shell says why and Runs and Market
 *  still work), tooltips that open after 500ms and then instantly, the ledger's confirmations, and the notices in the
 *  shell's own row: an unresolved Live run, a linked version the line does not hold and a refused paper action. */
export function App({ view }: { view: View | null }) {
  const first = useAtom(firstRun);
  if (first) return <FirstRun setup={first.setup} onReady={first.onReady} onOpen={() => firstRun.set(null)} />;
  const notices = <><UnresolvedRuns /><MissingVersion /><PaperRefusal /></>;
  return (
    <ViewProvider view={view ?? NO_VIEW}>
      <Tooltip.Provider delayDuration={500} skipDelayDuration={300}>
        <Shell notices={notices} />
        <LiveDialogs />
        <LedgerPages />
      </Tooltip.Provider>
    </ViewProvider>
  );
}
