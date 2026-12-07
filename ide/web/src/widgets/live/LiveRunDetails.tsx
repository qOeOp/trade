import { allCredentials, type LiveRun, type LiveTradingActions } from "../../model/liveTrading";
import { FormButton } from "../../ui/chat/Field";
import { dateTime, utcInstant } from "../../lib/time";
import { refusalText } from "../../model/liveLaunch";
import { useTimeZone } from "../../state/timeZone";
import { MARK } from "./LiveAccountCheck";
import { LiveActionFailure, useLiveAction } from "./LiveActionState";
import { LiveEvidenceList, LiveFacts } from "./LiveFacts";
import { Section } from "../../ui/Section";
import { useLiveRunView } from "../../state/liveRun";
import { useState } from "react";
import { LiveDialogFrame } from "./LiveDialogFrame";
import { KeyValues } from "../../ui/KeyValues";

const RESULT = { running: "Checking", passed: "Passed", failed: "Failed", unknown: "Unavailable" } as const;

/** A run that does not execute or reconcile: its latest account check, in the panel's rows, and Check account, which
 *  never starts it. */
function AccountCheck({ run, actions }: { run: LiveRun; actions: LiveTradingActions }) {
  const check = useLiveAction(), zone = useTimeZone(), last = run.accountCheck;
  const note = last?.state === "failed" ? (last.code ? refusalText(last.code) : null)
    : last?.state === "running" ? "Refresh observations to read its result."
    : last?.state === "passed" && !(actions.start && run.sourceHash) ? "Starting is currently unavailable. Wait, then refresh observations." : null;
  return <Section title="Account check">
    <div className="space-y-2">
      {last ? <dl role="status" className="divide-y divide-line">
        <div className="flex items-center justify-between gap-x-4 py-1"><dt className="shrink-0 text-fg-faint">Result</dt>
          <dd className={`flex items-center gap-1.5 ${last.state === "failed" ? "text-fail-fg" : ""}`}><span aria-hidden="true" className="flex shrink-0">{MARK[last.state]}</span>{RESULT[last.state]}</dd></div>
        <div className="flex items-baseline justify-between gap-x-4 py-1"><dt className="shrink-0 text-fg-faint">Checked at</dt>
          <dd className="tabular-nums">{last.readAt ? <time dateTime={last.readAt}>{dateTime(utcInstant(last.readAt), zone)}</time> : "Unknown"}</dd></div>
      </dl> : <p className="text-fg-muted">No account-check result for the current run phase.</p>}
      {note && <p className="text-fg-muted">{note}</p>}
      <div className="flex flex-wrap gap-2">
        <FormButton disabled={!actions.preflight || check.busy} onClick={() => void check.submit(() => actions.preflight?.(run.id))}>{check.busy ? "Submitting check…" : "Check account"}</FormButton>
      </div>
      <p className="text-small text-fg-faint">Opens a read-only exchange connection; startup checks again.</p>
      <LiveActionFailure failed={check.failed} />
    </div>
  </Section>;
}

/** The same selected Live run as the canvas and Trades, including without a research view. An unresolved run's
 *  Recovery comes first and open: it is what the owner came to do. */
export function LiveRunDetails() {
  const { run, view, actions } = useLiveRunView();
  if (!run) return <p className="p-4 text-dense text-fg-faint">Select a live run to inspect its recorded observations.</p>;
  const unresolved = run.hostState === "unresolved";
  // The key version bound to the run at prepare, not the one selected now.
  const versions = allCredentials(view).filter((item) => item.runIds.includes(run.id)), bound = versions.length === 1 ? versions[0] : undefined;
  const recovery = <Section title="Recovery" open={unresolved}><LiveRecovery runId={run.id} actions={actions} /></Section>;
  return <div className="space-y-3 px-3 pb-4 text-dense">
    <div className="pt-3"><h2 className="break-words font-semibold">{run.candidate}</h2><p className="mt-1 text-small text-fg-faint">{run.symbols?.join(", ")}</p></div>
    {unresolved && recovery}
    <LiveFacts title="Account observation" facts={run.account} />
    {run.mode !== "run" && run.mode !== "reconcile" && <AccountCheck run={run} actions={actions} />}
    <LiveFacts title="Run status" facts={[...run.host, ...run.continuity ?? [],
      ...bound ? [{ label: "Key local copy", value: bound.available === null ? null : bound.available ? "Available" : "Unavailable" }] : []]} />
    {(run.ended || run.execution.some((f) => f.value !== null)) && <LiveFacts title="Native completion" facts={run.execution} />}
    <LiveFacts title="Stopping and custody" facts={run.ending} />
    <LiveFacts title="Frozen plan" facts={[...run.config, { label: "Bound key", value: bound?.ref ?? null },
      ...bound ? [{ label: "Key saved", value: bound.savedAt, format: "nanoseconds" as const }] : []]} />
    <Section title="Source and evidence" open={false}>
      <LiveFacts title="Run identity" facts={[{ label: "Run", value: run.id }, { label: "Actual source", value: run.sourceHash }, { label: "Entry class", value: run.entryClass }, { label: "Runtime", value: run.runtimeDigest }]} />
      <LiveReview run={run} inspect={actions.inspect} />
      <LiveEvidenceList evidence={run.evidence} />
    </Section>
    {!unresolved && recovery}
  </div>;
}

function LiveRecovery({ runId, actions }: { runId: string; actions: LiveTradingActions }) {
  const [open, setOpen] = useState(false), action = useLiveAction();
  return <div className="space-y-2">
    <div className="flex flex-wrap gap-2">
      <FormButton disabled={!actions.reconcile || action.busy} onClick={() => setOpen(true)}>Reconcile account…</FormButton>
    </div>
    <p className="text-small text-fg-faint">Local cleanup is automatic; it checks retained host state and resources and does not contact the exchange.</p>
    <LiveActionFailure failed={action.failed} />
    <LiveDialogFrame open={open} close={() => setOpen(false)} narrow title="Reconcile this account"
      description="Connect using this run's original credentials and native reconciliation."
      footer={<><FormButton onClick={() => setOpen(false)}>Cancel</FormButton>
        <FormButton primary disabled={!actions.reconcile || action.busy} onClick={() => { if (actions.reconcile) void action.submit(async () => { await actions.reconcile!(runId); setOpen(false); }); }}>{action.busy ? "Submitting…" : "Connect and reconcile"}</FormButton></>}>
      <div className="space-y-4"><p className="text-fg-muted">This opens a new real exchange connection. It does not resume strategy callbacks and is not a general close-all action. The result may remain unresolved.</p>
        <p className="break-all font-mono text-small text-fg-faint">{runId}</p><LiveActionFailure failed={action.failed} /></div>
    </LiveDialogFrame>
  </div>;
}

const known = (value: unknown) => typeof value === "string" || typeof value === "number" ? String(value) : "Unknown";

function LiveReview({ run, inspect }: { run: LiveRun; inspect: LiveTradingActions["inspect"] }) {
  const action = useLiveAction(), review = run.review;
  return <Section title="Research review">
    <div className="space-y-3">
      {run.reviewError ? <p className="text-dense text-fail-fg">Review could not be read · {run.reviewError}. Registration status is unknown.</p> : review ? <>
        <KeyValues items={[["Research commit", <span className="break-all">{review.research_at}</span>],
          ["Replay evidence", review.evidence.map((row) => `trial ${row.trial_id} · ${row.starting_balance_usdt} USDT`).join(", ")]]} />
        {review.validations.length === 0 ? <p className="text-dense text-fg-muted">No registrations at this exact research commit.</p>
          : <ul className="space-y-2">{review.validations.map((row, index) => <li key={index} className="rounded-control border border-line p-2 text-small">
            <p>Registration {known(row.registration_id)} · {known(row.status)}</p>
            <p className="text-fg-faint">UTC research window · {known(row.window_start)} → {known(row.window_end)}</p>
          </li>)}</ul>}
        <p className="text-small text-fg-faint">{review.validation_note}</p>
      </> : <p className="text-dense text-fg-faint">Review has not been read. This is different from having no registrations.</p>}
      <FormButton disabled={!inspect || action.busy} onClick={() => void action.submit(() => inspect?.(run.id))}>{action.busy ? "Reading…" : "Read frozen review"}</FormButton>
    </div>
  </Section>;
}
