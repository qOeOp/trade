import type { MouseEvent } from "react";
import { Icon } from "../../icons/Icon";
import { placeOf } from "../../lib/place";
import { useAtom } from "../../state/atom";
import { activeRun, isStarting, startDialog, starting, stopDialog, usePaperRuns, usePaperService, useStartClosed, useStopping } from "../../state/paper";
import { useNow } from "../../ui/hooks/useNow";
import { waited } from "./PaperStartStatus";
import { Spinner, Pressable } from "../../ui/primitives";
import { Tip } from "../../ui/Tip";

/** The ▶ after a version, as IntelliJ's run mark beside a line: a click asks to run it on paper, showing the
 *  contracts (its last research replay's to start with); on a running version it is a red ■, which asks to stop.
 *  It shows while its row or node is hovered (a `group`), and only when the page reaches a paper daemon. */
export function PaperButton({ id }: { id: string }) {
  const service = usePaperService();
  const listing = usePaperRuns();
  const own = useAtom(starting), since = [...own].find(([key]) => placeOf(key).id === id)?.[1], pendingStart = isStarting(id, own, listing);
  const run = activeRun(listing, id), limit = useStartClosed(id);
  const pendingStop = useStopping(run);
  if (service !== "present") return null;
  const busy = pendingStart || pendingStop;
  const click = (e: MouseEvent) => {
    e.stopPropagation();
    if (busy) return;
    if (run) stopDialog.set(run);
    else startDialog.set(id);
  };
  const label = pendingStart ? "Starting paper…" : pendingStop ? "Stopping paper…" : run ? "Stop and seal" : "Run paper…";
  const tip = pendingStart ? <StartWait since={since ?? null} />
    : run || busy ? label : limit ?? label;
  return (
    <Tip side="bottom" content={tip}>
      <Pressable aria-label={label} aria-busy={busy} aria-disabled={busy} onClick={click} onPointerDown={(e) => e.stopPropagation()} onDoubleClick={(e) => e.stopPropagation()}
              className={`nodrag nopan grid size-5 shrink-0 place-items-center rounded-control transition-[opacity,background-color] ${busy ? "cursor-progress opacity-100" : "opacity-0 hover:bg-hover active:bg-pressed focus-visible:opacity-100 group-hover:opacity-100"} ${pendingStop ? "animate-pulse" : ""}`}>
        {pendingStart ? <Spinner className="text-icon" /> : <Icon name={run ? "stop" : "run"} size={12} tone={run ? "fail" : limit ? undefined : "meets"} />}
      </Pressable>
    </Tip>
  );
}

/** The tip of a ▶ whose start is in flight: how long it has waited and what the server is doing. */
function StartWait({ since }: { since: number | null }) {  // null: started from another page or device
  const now = useNow(1000);
  return <span>Starting paper{since === null ? "" : ` · ${waited(now - since)}`} <span className="text-fg-faint">· preparing image and containers; the Runs page opens when it is accepted</span></span>;
}
