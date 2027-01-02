import { Tooltip } from "radix-ui";
import { FirstRun } from "./widgets/FirstRun";
import type { View } from "./model/types";
import { NO_VIEW, ViewProvider } from "./model/view";
import { useAtom } from "./state/atom";
import { firstRun } from "./state/firstRun";
import { usePhone } from "./state/phone";
import { PhoneShell } from "./shell/phone/PhoneShell";
import { Shell } from "./shell/Shell";
import { MissingVersion } from "./widgets/MissingVersion";
import { PaperRefusal } from "./widgets/paper/PaperRefusal";
import { SessionNotice } from "./widgets/SessionNotice";
import { LiveDialogs } from "./widgets/live/LiveDialogs";
import { LedgerPages } from "./widgets/ledger/LedgerPages";
import { UnresolvedRuns } from "./widgets/live/UnresolvedRuns";

/** Providers only, and which shell: the view model for everyone (null until there is one, when each shell says why
 *  and Runs and Market still work), tooltips that open after 500ms and then instantly; in the desktop's layout, over the phone's,
 *  an expired session (over a first start too), a refused paper action, the ledger's confirmations and, on the desktop, an
 *  unresolved Live run and a linked version the line does not hold. */
export function App({ view }: { view: View | null }) {
  const phone = usePhone();
  const first = useAtom(firstRun);
  const over = "fixed left-1/2 top-12 z-50 flex w-max max-w-[min(32rem,calc(100vw-32px))] -translate-x-1/2 flex-col gap-2 empty:hidden";
  if (first) return <><FirstRun setup={first.setup} onReady={first.onReady} onOpen={() => firstRun.set(null)} /><div className={over}><SessionNotice /></div></>;
  const notices = <><SessionNotice />{!phone && <UnresolvedRuns />}{!phone && <MissingVersion />}<PaperRefusal /></>;
  return (
    <ViewProvider view={view ?? NO_VIEW}>
      <Tooltip.Provider delayDuration={500} skipDelayDuration={300}>
        {phone ? <PhoneShell /> : <Shell notices={notices} />}
        <LiveDialogs />
        <LedgerPages />
        {phone && <div className={over}>{notices}</div>}
      </Tooltip.Provider>
    </ViewProvider>
  );
}
