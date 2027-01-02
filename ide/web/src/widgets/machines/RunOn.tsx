import { ago } from "../../lib/format";
import { HERE, type Place } from "../../lib/place";
import { ACTIVE } from "../../model/chain";
import { machinesDialog, useMachines, type Machine } from "../../state/machines";
import { startDialog, usePaperRuns, useListingAt, useStartBlocks } from "../../state/paper";
import { useNow } from "../../ui/hooks/useNow";
import { TextButton } from "../../ui/TextButton";
import { PlaceList } from "./PlaceList";

export const gibFree = (mib: number) => `${(Math.max(0, mib) / 1024).toFixed(1)} GB free for runs`;

/** Why `candidate` cannot start at each place now, a run of it there included: a machine runs one of a version. */
export function useRunOn(candidate: string): (place: Place) => string | null {
  const block = useStartBlocks(candidate), runs = usePaperRuns()?.runs ?? [];
  return (place) => {
    const run = runs.find((r) => r.candidate === candidate && (r.machine ?? null) === place && ACTIVE.has(r.state));
    return block(place) ?? (run ? `Run ${run.paper_id} of this version is running ${place ? `on ${place}` : "here"}; stop it first` : null);
  };
}

/** Where a Paper run starts: this computer or a registered machine, each with its version, its free room or why it cannot
 *  take the start now, before it is asked. */
export function RunOn({ candidate, value, onChange, disabled }: { candidate: string; value: Place; onChange: (place: Place) => void; disabled: boolean }) {
  const all = useMachines(), here = useListingAt(null), why = useRunOn(candidate), now = useNow(5000);
  const register = <TextButton className="-mx-1" disabled={disabled} onClick={() => { startDialog.set(null); machinesDialog.set({ page: "register", back: () => startDialog.set(candidate) }); }}>Register a machine…</TextButton>;
  if (!all.length) return <p className="flex items-center gap-1 text-fg-muted"><span className="mr-3 text-fg-faint">Runs on</span>{HERE} · {register}</p>;
  const state = (place: Place, machine?: Machine) => {
    const blocked = why(place), free = (machine ? machine.paper.value : here)?.memory?.free;
    const version = machine?.paper.value?.start?.version, late = machine?.paper.error && machine.paper.at !== null ? ` · last answered ${ago(machine.paper.at * 1000, now)} ago` : "";
    return blocked ? `${blocked}${late}` : [version && `Version ${version}`, free !== undefined && gibFree(free)].filter(Boolean).join(" · ") || "Ready";
  };
  return <PlaceList places={[null, ...all.map((m) => m.name)].map((place) => ({ place, text: state(place, all.find((m) => m.name === place)), blocked: why(place) !== null }))}
    value={value} onChange={onChange} disabled={disabled} foot={register} />;
}
