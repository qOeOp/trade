import { useEffect, useState } from "react";
import { Dialog } from "radix-ui";
import { ACTIVE } from "../../model/chain";
import { confirmCutover, readLedger, withdrawCutover, type RunningLedger, type SetupRefusal } from "../../lib/setupApi";
import { plural } from "../../lib/format";
import { showLedger } from "../../state/ledgerPages";
import { usePaperRuns } from "../../state/paper";
import { FormButton } from "../../ui/Field";
import { PANEL, SCRIM } from "../../ui/primitives";
import { Failure } from "../FirstRun";

/** The line of product version `version`, as deploy/generation.py names it: v0.<minor> before 1.0, v<major> after. */
export const lineOf = (version: string) => {
  const found = /^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$/.exec(version);
  return found ? (found[1] === "0" ? `v0.${Number(found[2])}` : `v${Number(found[1])}`) : null;
};

/** What a move to a later line ends, said before it is confirmed: the ledger in use, and Paper's runs. */
export function Ends({ ledger, running }: { ledger: RunningLedger; running: string[] | null }) {
  return (
    <ul className="grid list-disc gap-2 pl-4">
      <li>
        The ledger of line {ledger.line} stops taking research. {ledger.local
          ? "It is not published, so it is kept as an archive on this computer, with every earlier line's, for good."
          : `It is kept as the branch ${ledger.line} of ${ledger.repository ?? "your DoltHub repository"}, whose main the new line's ledger replaces (a forced push), and as an archive on this computer.`}
        {" "}Research goes on in a new, empty ledger of the new line.
      </li>
      <li>{running === null ? "Any Paper run is stopped and sealed (Paper's runs cannot be read just now)."
        : running.length === 0 ? "No Paper run is running." : <>{plural(running.length, "Paper run")} {running.length === 1 ? "is" : "are"} stopped and sealed: {running.join(", ")}.</>}</li>
    </ul>
  );
}

/** The user's confirmation of a move to a later version line (docs/plans/product-distribution-20261208.zh.md §4.4,
 *  §4.7), linked from the setup container's CONFIRM_IN_IDE: it says what the move ends and writes the confirmation
 *  down for the setup container, which makes the move, ending Paper's runs, when no replay runs. Until then nothing changes. */
export function ConfirmCutover({ version, close }: { version: string | null; close: () => void }) {
  const [ledger, setLedger] = useState<RunningLedger | null | "reading">("reading");
  const [refusal, setRefusal] = useState<SetupRefusal | null>(null);
  const [asking, setAsking] = useState(false);
  const runs = usePaperRuns()?.runs ?? null;
  const running = runs && runs.filter((r) => ACTIVE.has(r.state)).map((r) => r.candidate ?? `#${r.paper_id}`);
  useEffect(() => { void readLedger().then(setLedger); }, []);
  const act = async (call: () => Promise<RunningLedger | SetupRefusal>) => {
    setAsking(true);
    const answer = await call();
    setAsking(false);
    if ("code" in answer) setRefusal(answer); else { setRefusal(null); setLedger(answer); showLedger(answer); }
  };
  const line = version ? lineOf(version) : null;

  let body;
  if (ledger === "reading") body = <p className="text-fg-muted">Reading the ledger…</p>;
  else if (ledger === null) body = <p className="text-fg-muted">The ledger service does not answer this page. Reload it once the ledger runs.</p>;
  else if (ledger.refusal) body = (
    <>
      <p className="text-fg-muted">The ledger cannot be read just now, so this page cannot say what the move ends. Reload it once the ledger answers.</p>
      <Failure refusal={ledger.refusal} />
    </>
  );
  else if (ledger.cutover) body = (
    <>
      <p>You confirmed the move to version {ledger.cutover.version} (line {ledger.cutover.line}). It happens the next time your Agent prepares this deployment while no replay or Paper comparison runs; until then research goes on on line {ledger.line}.</p>
      {refusal && <Failure refusal={refusal} />}
      <div><FormButton disabled={asking} onClick={() => void act(withdrawCutover)}>Take it back</FormButton></div>
    </>
  );
  else if (!version || !line) body = <p className="text-fg-muted">No new version line is waiting for you to confirm. Your Agent links here when one is.</p>;
  else body = (
    <>
      <p>Version {version} starts line {line}. Moving to it ends what this deployment runs on line {ledger.line}:</p>
      <Ends ledger={ledger} running={running} />
      <p className="text-fg-muted">Until you confirm, this deployment stays on line {ledger.line}'s newest version and research goes on as now.</p>
      {refusal && <Failure refusal={refusal} />}
      <div><FormButton primary disabled={asking} onClick={() => void act(() => confirmCutover(version))}>Move to version {version}</FormButton></div>
    </>
  );
  return (
    <Dialog.Root open onOpenChange={(next) => { if (!next) close(); }}>
      <Dialog.Portal>
        <Dialog.Overlay className={SCRIM} />
        <Dialog.Content className={PANEL}>
          <div>
            <Dialog.Title className="text-ui font-semibold">Move to a new version line</Dialog.Title>
            <Dialog.Description className="text-fg-muted">Only you confirm this; your Agent cannot.</Dialog.Description>
          </div>
          {body}
          <div className="flex justify-end pt-1"><FormButton onClick={close}>Close</FormButton></div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
