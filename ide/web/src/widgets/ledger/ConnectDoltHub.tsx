import { useEffect, useState, type ReactNode } from "react";
import { connectDoltHub, makeKey, namesRepository, readLedger, stepLine, type RunningLedger } from "../../lib/setupApi";
import { showLedger } from "../../state/ledgerPages";
import { FormButton, TextField } from "../../ui/Field";
import { Actions, PanelDialog } from "../../ui/PanelDialog";
import { External } from "../../ui/primitives";
import { Typing } from "../../ui/Typing";
import { CopyKey, Failure } from "../FirstRun";
import { useAsk } from "./useAsk";

const POLL_MS = 1000;

/** What connecting means, said before anything is made. */
function Consequences() {
  return (
    <div className="grid gap-2 border-l-2 border-misses pl-2">
      <p>The DoltHub repository is public. Everything this ledger records is published there for good: complete strategy source, results and judgments. It cannot be taken back.</p>
      <p>What the ledger recorded until now is published once, as it is now. No one outside can check that it was not edited before, so its earlier history cannot be shown unedited.</p>
      <p className="text-fg-muted">You register the DoltHub account and create the repository yourself. Research goes on whether or not you connect.</p>
    </div>
  );
}

/** Connecting a ledger kept on this computer to DoltHub, the user's own step: the key made here, added to their
 *  account, then the ledger restarted with it (refused while something runs) and published. The service decides
 *  everything; this only asks and shows. */
export function ConnectDoltHub({ close }: { close: () => void }) {
  const [ledger, setLedger] = useState<RunningLedger | null | "reading">("reading");
  const [repository, setRepository] = useState("");
  const { refusal, asking, ask } = useAsk(setLedger);
  useEffect(() => { void readLedger().then(setLedger); }, []);
  const running = typeof ledger === "object" && ledger?.connect.state === "running";
  useEffect(() => {
    if (!running) return;
    const timer = window.setInterval(() => void readLedger().then((next) => { if (next) { setLedger(next); showLedger(next); } }), POLL_MS);
    return () => window.clearInterval(timer);
  }, [running]);

  let body, actions: ReactNode;
  if (ledger === "reading") body = <p className="text-fg-muted">Reading the ledger…</p>;
  else if (ledger === null) body = <p className="text-fg-muted">The ledger service does not answer this page. Reload it once the ledger runs.</p>;
  else if (!ledger.local && ledger.repository) body = (
    <p>This ledger is published to <External href={`https://www.dolthub.com/repositories/${ledger.repository}`}>{ledger.repository}</External>. The ledger service publishes every change from now on.</p>
  );
  else if (running) body = <Typing text={stepLine(ledger.connect.step)} busy className="text-value text-fg-muted" />;
  else if (!ledger.public_key) {
    actions = <Actions close={close}><FormButton primary disabled={asking} onClick={() => void ask(makeKey)}>Make a DoltHub key</FormButton></Actions>;
    body = <>
      <Consequences />
      {refusal && <Failure refusal={refusal} />}
    </>;
  } else {
    actions = null;
    body = <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); if (namesRepository(repository)) void ask(() => connectDoltHub(repository)); }}>
      <Consequences />
      <p className="text-fg-muted">Add this key to your DoltHub account; the ledger made it on this machine and keeps its private half.</p>
      <CopyKey text={ledger.public_key} />
      <p><External href="https://www.dolthub.com/settings/credentials">Open DoltHub credentials</External> · <External href="https://www.dolthub.com/profile/new-repository">Create a repository</External></p>
      <TextField label="Repository" hint="owner/repository, or the address of its DoltHub page. An empty repository takes this ledger." value={repository} onValue={setRepository}
        placeholder="owner/repository" spellCheck={false} autoFocus />
      {(refusal ?? ledger.connect.refusal) && <Failure refusal={(refusal ?? ledger.connect.refusal)!} />}
      <p className="text-fg-muted">The ledger restarts to read the key, so connecting waits until no Paper run or command is writing.</p>
      <Actions close={close}><FormButton primary type="submit" disabled={asking || !namesRepository(repository)}>Publish this ledger</FormButton></Actions>
    </form>;
  }
  return (
    <PanelDialog busy={running} close={close} actions={actions} title="Connect DoltHub" note="Publish this ledger to a DoltHub repository of your own.">
      {body}
    </PanelDialog>
  );
}
