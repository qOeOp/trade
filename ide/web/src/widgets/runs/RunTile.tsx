import { dateTime, type TimeZone } from "../../lib/time";
import { useTimeZone } from "../../state/timeZone";
import type { ReactNode } from "react";
import { runKey, runName, type PaperRun } from "../../lib/paperApi";
import { ACTIVE, continuable } from "../../model/chain";
import { ending } from "../../model/ending";
import { unresumable } from "../../model/recovery";
import { LAG_MS, waitingText, waitingUntil } from "../../model/observation";
import { copyText } from "../../lib/clipboard";
import { locate, openSource } from "../../state/editors";
import { isKnown } from "../../state/selection";
import { activeRun, deleteDialog, deleting, startDialog, startPaper, stopDialog, resuming, useLifecycleBusy, useListingAt, useStartBlocked, useStartClosed, useStarting, useStopping } from "../../state/paper";
import { resumePaper } from "../../state/paperRunActions";
import { usePhone } from "../../state/phone";
import { useAtom } from "../../state/atom";
import type { DataRole } from "../../theme/roles";
import { ActionButton } from "../../ui/ActionGroup";
import { Menu, MenuItem, MenuSeparator } from "../../ui/ContextMenu";

/** A run's health in words and its tone: on a machine that does not answer (what it shows is of its last answer), running, data late, stopping, or how it ended (model/ending.ts),
 *  in the warning tone when its evidence is untrusted; an ended run whose recovery was refused says whether a
 *  resume can still pass (model/recovery.ts): Cannot resume in the fail tone, Recovery paused in the warning
 *  tone. The refusal's code is in the sentence beside the charts (widgets/paper/Observation.tsx). */
export function health(run: PaperRun, now: number, zone: TimeZone = "UTC"): { tone: DataRole; text: string; late: boolean } {
  if (run.unread !== undefined && run.state !== "sealed") return { tone: "misses", text: `${run.machine} ${run.away}`, late: true };
  if (run.recovery) return unresumable(run) ? { tone: "fail", text: "Cannot resume", late: false } : { tone: "misses", text: "Recovery paused", late: false };
  const lastBar = run.readings?.last_bar_ns != null ? run.readings.last_bar_ns / 1e6 : null;
  if (run.state === "running") {
    if (run.readings?.exceptions) return { tone: "fail", text: `${run.readings.exceptions}+ errors`, late: false };
    const until = waitingUntil(run);
    if (until !== null) return { tone: "misses", text: waitingText(until, now, zone), late: now - until > LAG_MS };
    if (lastBar !== null && now - lastBar > LAG_MS) return { tone: "misses", text: `No bar for ${Math.round((now - lastBar) / 60_000)} min`, late: true };
    return { tone: lastBar === null ? "misses" : "meets", text: lastBar === null ? "Waiting for the first bar" : "Running", late: false };
  }
  if (run.state === "stopping") return { tone: "misses", text: "Stopping", late: false };
  if (run.state !== "sealed") return { tone: "fail", text: "Ended, not sealed yet", late: false };
  const end = ending(run);
  return { tone: end.kind === "invalid" ? "misses" : "masked", text: end.text, late: false };
}

const sealedOn = (run: PaperRun, zone: TimeZone = "UTC") => (run.seal?.stopped_ns ? dateTime(run.seal.stopped_ns / 1e6, zone, "minute") : "");

/** How a sealed run ended and when, in the warning tone when invalid, with why it is, its refusal and
 *  whether the strategy raised (`errors`, the count where it is known): Stopped 31 Oct · 3 errors. */
export function Ended({ run, errors }: { run: PaperRun; errors?: ReactNode }) {
  const zone = useTimeZone();
  const end = ending(run), invalid = end.kind === "invalid", raised = errors ?? (end.exceptions && <span className="text-misses-fg">errors</span>);
  return (
    <span><span className={invalid ? "text-misses-fg" : ""}>{end.word} {sealedOn(run, zone)}</span>
      {end.detail && <span className={invalid ? "text-misses-fg" : ""}> · {end.detail}</span>}{raised && <> · {raised}</>}</span>
  );
}

/** The ■ Stop that asks to stop and seal a run, as IntelliJ's stop button; once sealed, a ▶ that runs the
 *  same contracts again: in the accent when the new run will continue the run's chain (model/chain.ts), as
 *  it does unless the run is invalid or a later run of them stands between, Continue, or Start for a run
 *  that never started; else Run again; while that start is in flight, a turning Starting…; off, saying which,
 *  while another run of the version is not sealed (one per version) or a start could only be refused
 *  (useStartBlocked). An ended run's Resume is off, saying why, when resuming can only be refused (model/recovery.ts)
 *  or another lifecycle operation holds the lock. Each says what it does beside its icon (ActionGroup). */
export function RunButton({ run }: { run: PaperRun }) {
  const place = run.machine ?? null, listing = useListingAt(place), runs = listing?.runs ?? [], go = continuable(run, runs), limit = useStartBlocked(run.candidate ?? "", place);
  const busy = useAtom(resuming).has(runKey(run)), pending = useStarting(run.candidate ?? "", place);
  const other = run.candidate === null ? undefined : activeRun(listing, run.candidate), refused = unresumable(run), halting = useStopping(run);
  const locked = useLifecycleBusy("Resume", { run: runKey(run) }), held = refused ? null : locked;
  if (!ACTIVE.has(run.state)) return (
    <ActionButton icon={pending ? "loading" : "run"} spinning={pending} disabled={pending} aria-disabled={other !== undefined || limit !== null}
                  tone={pending || go || limit ? undefined : "meets"}
                  className={`${limit ? "text-fg-muted" : go ? "text-link" : "text-fg"} disabled:cursor-progress`}
                  hint={pending ? undefined : other ? `Run ${other.paper_id} of this version is running; stop it first` : limit ?? undefined}
                  onClick={(e) => { e.stopPropagation(); if (!other && !limit) void startPaper(run.candidate ?? "", { symbols: run.symbols }, place); }}>
      {pending ? "Starting…" : ending(run).kind === "unstarted" ? "Start" : "Run again"}
    </ActionButton>
  );
  return (
    <>
      {(run.state === "ended" || run.state === "unsealed") && <ActionButton icon="run" disabled={busy} aria-disabled={refused || held !== null}
        className={refused || held ? "text-fg" : "text-link"} hint={refused ? `Cannot resume: ${run.recovery?.message}. Stop and seal keeps its evidence` : held ?? undefined}
        onClick={(e) => { e.stopPropagation(); if (!refused && !held) void resumePaper(run); }}>{busy ? "Resuming…" : "Resume"}</ActionButton>}
      <ActionButton icon={halting ? "loading" : "stop"} spinning={halting} tone={halting ? undefined : "fail"} className="text-fg disabled:cursor-progress"
                    disabled={halting} hint={halting ? undefined : "Stop the run and seal its evidence"}
                    onClick={(e) => { e.stopPropagation(); if (!halting) stopDialog.set(run); }}>{halting ? "Stopping…" : "Stop"}</ActionButton>
    </>
  );
}

/** The ▶ Run paper… for a version with no paper run: a click asks first, showing the contracts (its last
 *  research replay's to start with). */
export function StartButton({ candidate }: { candidate: string }) {
  const busy = useStarting(candidate), limit = useStartClosed(candidate);
  return (
    <ActionButton icon={busy ? "loading" : "run"} spinning={busy} tone={busy || limit ? undefined : "meets"} disabled={busy} className={`${limit ? "text-fg-muted" : "text-fg"} disabled:cursor-progress`}
                  hint={limit ?? undefined}
                  onClick={() => startDialog.set(candidate)}>
      {busy ? "Starting…" : "Run paper…"}
    </ActionButton>
  );
}

/** The Delete beside the ■ or ▶ that asks to delete the run shown; a run still running or not yet sealed
 *  has to be stopped first, so it is off until then, and while another lifecycle operation holds the lock;
 *  aria-disabled rather than disabled so that its tooltip still says why. */
export function DeleteButton({ run }: { run: PaperRun }) {
  const busy = useAtom(deleting).has(runKey(run)), sealed = run.state === "sealed", held = useLifecycleBusy("Delete", { run: runKey(run) });
  const off = !sealed || busy || held !== null;
  return (
    <ActionButton icon="delete" className="text-fg" aria-disabled={off} hint={!sealed ? "Stop and seal the run first" : held ?? "Delete this run…"}
                  onClick={(e) => { e.stopPropagation(); if (!off) deleteDialog.set(run); }}>{busy ? "Deleting…" : "Delete"}</ActionButton>
  );
}

/** A run's actions on right-click: stop, find its version in the graph, open its source, copy its id. Resume and
 *  Delete are off while another lifecycle operation holds the lock, as on the tile; Locate and Open source where the line
 *  drawn does not hold the version. */
export function RunMenu({ run, children }: { run: PaperRun; children: ReactNode }) {
  const id = run.candidate ?? "", halting = useStopping(run), held = useLifecycleBusy("Resume", { run: runKey(run) }) !== null;
  if (usePhone()) return children;  // a phone reads: starting, stopping and deleting wait for Desktop layout
  return (
    <Menu title={`${id} · ${runName(run)}`} items={<>
      {ACTIVE.has(run.state) && <MenuItem icon="stop" label={halting ? "Stopping…" : "Stop and seal…"} disabled={halting} run={() => stopDialog.set(run)} />}
      {(run.state === "ended" || run.state === "unsealed") && !unresumable(run) && <MenuItem icon="run" label="Resume this run" disabled={held} run={() => void resumePaper(run)} />}
      <MenuItem icon="locate" label="Locate version in graph" disabled={!isKnown(id)} run={() => locate(id)} />
      <MenuItem icon="file.python" label="Open source" disabled={!isKnown(id)} run={() => openSource(id)} />
      <MenuItem icon="copy" label="Copy run id" run={() => void copyText(runKey(run))} />
      {run.state === "sealed" && <><MenuSeparator /><MenuItem icon="delete" label="Delete run…" disabled={held} run={() => deleteDialog.set(run)} /></>}
    </>}>{children}</Menu>
  );
}
