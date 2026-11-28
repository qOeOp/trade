import { LiveEvidenceList, LiveFacts } from "./LiveFacts";
import { LiveRecovery } from "./LiveRecovery";
import { LiveReview } from "./LiveReview";
import { Section } from "../../ui/Section";
import { useLiveRunView } from "../../state/liveRun";

/** The same selected Live run as the canvas and Trades, including without a research view. An unresolved run's
 *  Recovery comes first and open: it is what the owner came to do. */
export function LiveRunDetails() {
  const { run, actions } = useLiveRunView();
  if (!run) return <p className="p-4 text-dense text-fg-faint">Select a live run to inspect its recorded observations.</p>;
  const unresolved = run.hostState === "unresolved";
  const recovery = <Section title="Recovery" open={unresolved}><LiveRecovery runId={run.id} actions={actions} /></Section>;
  return <div className="space-y-3 px-3 pb-4 text-dense">
    <div className="pt-3"><h2 className="break-words font-semibold">{run.candidate}</h2><p className="mt-1 text-small text-fg-faint">{run.symbols?.join(", ")}</p></div>
    {unresolved && recovery}
    <LiveFacts title="Account observation" facts={run.account} />
    <LiveFacts title="Run status" facts={[...run.host, ...run.continuity ?? []]} />
    {(run.ended || run.execution.some((f) => f.value !== null)) && <LiveFacts title="Native completion" facts={run.execution} />}
    <LiveFacts title="Stopping and custody" facts={run.ending} />
    <LiveFacts title="Frozen plan" facts={run.config} />
    <Section title="Source and evidence" open={false}>
      <LiveFacts title="Run identity" facts={[{ label: "Run", value: run.id }, { label: "Actual source", value: run.sourceHash }, { label: "Entry class", value: run.entryClass }, { label: "Runtime", value: run.runtimeDigest }]} />
      <LiveReview run={run} inspect={actions.inspect} />
      <LiveEvidenceList evidence={run.evidence} />
    </Section>
    {!unresolved && recovery}
  </div>;
}
