import { ago } from "../../lib/format";
import { remoteLive } from "../../lib/plane";
import { heldBy, unavailableReason } from "../../model/liveLaunchText";
import type { LiveTradingView } from "../../model/liveTrading";
import { slotHeld } from "../../model/liveLaunchRows";
import { machinesDialog, useMachines, type Machine } from "../../state/machines";
import { liveMachine, useLiveTrading } from "../../state/liveTrading";
import { useLiveDraft, useLivePlace } from "../../state/liveWorkspace";
import { usePaperPanel } from "../../state/paper";
import { useNow } from "../../ui/hooks/useNow";
import { TextButton } from "../../ui/TextButton";
import { gibFree } from "../machines/RunOn";
import { PlaceList, type At } from "../machines/PlaceList";

/** What a machine is for a Live run now: its version and free room, or why it takes none: a machine
 *  runs one Live run at a time, and any number of Paper runs its memory holds. */
function state({ live, paper }: Machine, view: LiveTradingView | undefined, held: string | null, chosen: boolean, now: number): { why: string | null; text: string } {
  const closed = view && unavailableReason(view);
  // Of the machine chosen that was read and is closed, the page itself says why.
  if (closed && !(chosen && view.availability === "ready")) return heldBy(view) === "reading" ? { why: null, text: closed }
    : { why: closed, text: live.error && live.at !== null ? `Last answered ${ago(live.at * 1000, now)} ago.` : "" };
  if (!live.value) return { why: null, text: "Reading it" };
  if (held) return { why: held, text: "" };
  const version = paper.value?.start?.version, free = paper.value?.memory?.free;
  return { why: null, text: [version && `Version ${version}`, free !== undefined && gibFree(free)].filter(Boolean).join(" · ") || "Ready" };
}

/** Where a Live run starts, and whose keys and notifications the settings show, on a page whose Live is on remote
 *  machines: one of the registered ones, each with its state. Nothing where this page's own server runs Live. Registering
 *  another is the Paper daemon's (paper/machines.py), so only a page with one offers it; its dialog opens over the settings,
 *  which keep what is typed in them: the machine shown stays the chosen one once there are two. */
export function LiveRunOn({ disabled, className }: { disabled: boolean; className?: string }) {
  const all = useMachines(), { machine } = useLivePlace(), { places } = useLiveTrading(), prepared = useLiveDraft()?.preparedId ?? null, now = useNow(5000);
  const paper = usePaperPanel();
  if (!remoteLive()) return null;
  const register = paper && <TextButton className="-mx-1" disabled={disabled} onClick={() => { liveMachine.set(machine); machinesDialog.set({ page: "register" }); }}>Register a machine…</TextButton>;
  if (!all.length) return register && <div className={`text-small ${className ?? ""}`}>{register}</div>;
  return <div className={className}><PlaceList places={all.map((m): At => {
      const view = places.find((p) => p.machine === m.name)?.view;
      return { place: m.name, ...state(m, view, slotHeld(view?.runs ?? [], prepared), m.name === machine, now) };
    })} value={machine ?? undefined}
    onChange={(place) => liveMachine.set(place)} disabled={disabled}
    foot={register} /></div>;
}
