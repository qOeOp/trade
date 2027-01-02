import { useEffect, useState } from "react";
import { ACTIVE } from "../../model/chain";
import { confirmCutover, readLedger, withdrawCutover, type RunningLedger } from "../../lib/setupApi";
import { plural } from "../../lib/format";
import { useWithdrawn } from "../../state/about";
import { showLedger } from "../../state/ledgerPages";
import { useListingAt } from "../../state/paper";
import { useResearchLines } from "../../state/researchLines";
import { FormButton } from "../../ui/Field";
import { Actions, PanelDialog } from "../../ui/PanelDialog";
import { Failure } from "../FirstRun";
import { useAsk } from "./useAsk";

/** The line of product version `version`, as deploy/generation.py names it: v0.<minor> before 1.0, v<major> after. */
export const lineOf = (version: string) => {
  const found = /^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$/.exec(version);
  return found ? (found[1] === "0" ? `v0.${Number(found[2])}` : `v${Number(found[1])}`) : null;
};

/** What a move to a later line ends, said before it is confirmed: the ledger in use, its open research lines (`open`), and
 *  Paper's runs. `stopped`: no research starts any more, so a line that still needs its closing history test can no longer be closed. */
export function Ends({ ledger, open, running, stopped = false }: { stopped?: boolean; ledger: RunningLedger; open: string[] | "reading" | null; running: string[] | null }) {
  return (
    <ul className="grid list-disc gap-2 pl-4">
      <li>
        The ledger of line {ledger.line} stops taking research. {ledger.local
          ? "It is not published, so it is kept as an archive on this computer, with every earlier line's, for good."
          : `It is kept as the branch ${ledger.line} of ${ledger.repository ?? "your DoltHub repository"}, whose main the new line's ledger replaces (a forced push), and as an archive on this computer.`}
        {" "}Research goes on in a new, empty ledger of the new line.
      </li>
      <li>{open === null || open === "reading" ? `A research line still open can be neither continued nor closed after the move (the lines ${open ? "are being read" : "cannot be read just now"}).`
        : open.length === 0 ? "No research line is open."
        : <>{plural(open.length, "research line")} {open.length === 1 ? "is" : "are"} open and can be neither continued nor closed after the move: {open.join(", ")}. {stopped ? "One that still needs its closing history test can no longer be closed; close any other you want closed before you confirm." : "Close what you want closed before you confirm."}</>}</li>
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
  const { refusal, asking, ask } = useAsk((answer) => { setLedger(answer); showLedger(answer); });
  const runs = useListingAt(null)?.runs ?? null;
  const running = runs && runs.filter((r) => ACTIVE.has(r.state)).map((r) => r.candidate ?? `#${r.paper_id}`);
  const index = useResearchLines(), open = index.error ? null : !index.loaded || index.loading ? "reading" : index.lines.filter((l) => !l.closed).map((l) => l.name);
  useEffect(() => { void readLedger().then(setLedger); }, []);
  const line = version ? lineOf(version) : null, withdrawn = useWithdrawn();
  const stopped = withdrawn && ledger && ledger !== "reading" && (
    <p>The installed version {withdrawn} was withdrawn and line {ledger.line} has no newer one, so research has stopped: no version can be registered, and no replay or history test starts. Paper runs go on until the move.</p>
  );

  let body, actions;
  if (ledger === "reading") body = <p className="text-fg-muted">Reading the ledger…</p>;
  else if (ledger === null) body = <p className="text-fg-muted">The ledger service does not answer this page. Reload it once the ledger runs.</p>;
  else if (ledger.refusal) body = (
    <>
      <p className="text-fg-muted">The ledger cannot be read just now, so this page cannot say what the move ends. Reload it once the ledger answers.</p>
      <Failure refusal={ledger.refusal} />
    </>
  );
  else if (ledger.cutover) {
    actions = <Actions close={close} before={<FormButton disabled={asking} onClick={() => void ask(withdrawCutover)}>Take it back</FormButton>} />;
    body = <>
      <p>You confirmed the move to version {ledger.cutover.version} (line {ledger.cutover.line}). It happens the next time your Agent prepares this deployment while no replay or Paper comparison runs{stopped ? "." : `; until then research goes on on line ${ledger.line}.`}</p>
      {stopped}
      {refusal && <Failure refusal={refusal} />}
    </>;
  } else if (!version || !line) body = <p className="text-fg-muted">No new version line is waiting for you to confirm. Your Agent links here when one is.</p>;
  else {
    actions = <Actions close={close}><FormButton primary disabled={asking} onClick={() => void ask(() => confirmCutover(version))}>Move to version {version}</FormButton></Actions>;
    body = <>
      {stopped}
      <p>Version {version} starts line {line}. Moving to it ends what this deployment runs on line {ledger.line}:</p>
      <Ends ledger={ledger} open={open} running={running} stopped={!!stopped} />
      {!stopped && <p className="text-fg-muted">Until you confirm, this deployment stays on line {ledger.line}'s newest version and research goes on as now.</p>}
      {refusal && <Failure refusal={refusal} />}
    </>;
  }
  return (
    <PanelDialog close={close} actions={actions} title="Move to a new version line" note="Only you confirm this; your Agent cannot.">
      {body}
    </PanelDialog>
  );
}
