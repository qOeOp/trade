import { useEffect, useState } from "react";
import { Dialog } from "radix-ui";
import { connectDoltHub, makeKey, namesRepository, readLedger, stepLine, type RunningLedger, type SetupRefusal } from "../../lib/setupApi";
import { showLedger } from "../../state/ledgerPages";
import { FormButton, TextField } from "../../ui/Field";
import { External, PANEL, SCRIM } from "../../ui/primitives";
import { Typing } from "../../ui/Typing";
import { CopyKey, Failure } from "../FirstRun";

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
  const [refusal, setRefusal] = useState<SetupRefusal | null>(null);
  const [asking, setAsking] = useState(false);
  const answered = (answer: RunningLedger | SetupRefusal) => {
    if ("code" in answer) setRefusal(answer); else { setRefusal(null); setLedger(answer); }
  };
  useEffect(() => { void readLedger().then(setLedger); }, []);
  const running = typeof ledger === "object" && ledger?.connect.state === "running";
  useEffect(() => {
    if (!running) return;
    const timer = window.setInterval(() => void readLedger().then((next) => { if (next) { setLedger(next); showLedger(next); } }), POLL_MS);
    return () => window.clearInterval(timer);
  }, [running]);
  const act = async (call: () => Promise<RunningLedger | SetupRefusal>) => { setAsking(true); answered(await call()); setAsking(false); };

  let body;
  if (ledger === "reading") body = <p className="text-fg-muted">Reading the ledger…</p>;
  else if (ledger === null) body = <p className="text-fg-muted">The ledger service does not answer this page. Reload it once the ledger runs.</p>;
  else if (!ledger.local && ledger.repository) body = (
    <p>This ledger is published to <External href={`https://www.dolthub.com/repositories/${ledger.repository}`}>{ledger.repository}</External>. The ledger service publishes every change from now on.</p>
  );
  else if (running) body = <Typing text={stepLine(ledger.connect.step)} busy className="text-value text-fg-muted" />;
  else if (!ledger.public_key) body = (
    <>
      <Consequences />
      {refusal && <Failure refusal={refusal} />}
      <div><FormButton primary disabled={asking} onClick={() => void act(makeKey)}>Make a DoltHub key</FormButton></div>
    </>
  );
  else body = (
    <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); if (namesRepository(repository)) void act(() => connectDoltHub(repository)); }}>
      <Consequences />
      <p className="text-fg-muted">Add this key to your DoltHub account; the ledger made it on this machine and keeps its private half.</p>
      <CopyKey text={ledger.public_key} />
      <p><External href="https://www.dolthub.com/settings/credentials">Open DoltHub credentials</External> · <External href="https://www.dolthub.com/profile/new-repository">Create a repository</External></p>
      <TextField label="Repository" hint="owner/repository, or the address of its DoltHub page. An empty repository takes this ledger." value={repository} onValue={setRepository}
        placeholder="owner/repository" spellCheck={false} autoFocus />
      {(refusal ?? ledger.connect.refusal) && <Failure refusal={(refusal ?? ledger.connect.refusal)!} />}
      <p className="text-fg-muted">The ledger restarts to read the key, so connecting waits until no Paper run or command is writing.</p>
      <div><FormButton primary type="submit" disabled={asking || !namesRepository(repository)}>Publish this ledger</FormButton></div>
    </form>
  );
  return (
    <Dialog.Root open onOpenChange={(next) => { if (!next && !running) close(); }}>
      <Dialog.Portal>
        <Dialog.Overlay className={SCRIM} />
        <Dialog.Content className={PANEL}>
          <div>
            <Dialog.Title className="text-ui font-semibold">Connect DoltHub</Dialog.Title>
            <Dialog.Description className="text-fg-muted">Publish this ledger to a DoltHub repository of your own.</Dialog.Description>
          </div>
          {body}
          <div className="flex justify-end pt-1"><FormButton disabled={running} onClick={close}>Close</FormButton></div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
