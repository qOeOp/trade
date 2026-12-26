import { ago } from "../../lib/format";
import type { Place } from "../../lib/place";
import { remoteLive } from "../../lib/plane";
import { refusalText } from "../../model/liveLaunch";
import { slotHeld } from "../../model/liveLaunchRows";
import { machinesDialog, useMachines, type Machine } from "../../state/machines";
import { useLiveTrading } from "../../state/liveTrading";
import { liveMachine, useLiveDraft, useLivePlace } from "../../state/liveWorkspace";
import { useNow } from "../../ui/hooks/useNow";
import { TextButton } from "../../ui/TextButton";
import { gibFree } from "../machines/RunOn";
import { PlaceList } from "../machines/PlaceList";

/** What a machine is for a Live run now: its version and free room, or why it takes none: a machine
 *  runs one Live run at a time, and any number of Paper runs its memory holds. */
function state({ live, paper }: Machine, held: string | null, now: number): { text: string; blocked: boolean } {
  if (live.error) return { blocked: true, text: `${refusalText(live.error.code, live.error.message)}${live.at !== null ? ` Last answered ${ago(live.at * 1000, now)} ago.` : ""}` };
  if (!live.value) return { blocked: true, text: "Reading it" };
  if (held) return { blocked: true, text: held };
  const version = paper.value?.start?.version, free = paper.value?.memory?.free;
  return { blocked: false, text: [version && `Version ${version}`, free !== undefined && gibFree(free)].filter(Boolean).join(" · ") || "Ready" };
}

/** Where a Live run starts, and whose keys and notifications the settings show, on a page whose Live is on remote
 *  machines: one of the registered ones, each with its state. Nothing where this page's own server runs Live. */
export function LiveRunOn({ disabled, className }: { disabled: boolean; className?: string }) {
  const all = useMachines(), { machine } = useLivePlace(), { places } = useLiveTrading(), prepared = useLiveDraft()?.preparedId ?? null, now = useNow(5000);
  if (!remoteLive()) return null;
  const register = <TextButton className="-mx-1" onClick={() => machinesDialog.set({ page: "register" })}>Register a machine…</TextButton>;
  if (!all.length) return <div className={`text-dense ${className ?? ""}`}>{register}</div>;
  return <div className={className}><PlaceList wide places={all.map((m): { place: Place; text: string; blocked: boolean } => ({ place: m.name, ...state(m, slotHeld(places.find((p) => p.machine === m.name)?.view.runs ?? [], prepared), now) }))} value={machine ?? undefined}
    onChange={(place) => liveMachine.set(place)} disabled={disabled}
    foot={register} /></div>;
}
