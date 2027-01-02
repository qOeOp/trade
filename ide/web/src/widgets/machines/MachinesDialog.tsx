import { useState, type ReactNode } from "react";
import { ago, plural } from "../../lib/format";
import { ApiError } from "../../lib/transport";
import { ACTIVE } from "../../model/chain";
import { useAtom } from "../../state/atom";
import { confirmMachine, machinesDialog, proposeMachine, readMachine, removeMachine, useMachines, type Machine, type Proposed } from "../../state/machines";
import { startDialog } from "../../state/paper";
import { useNow } from "../../ui/hooks/useNow";
import { FieldLabel, FormButton, TextField } from "../../ui/Field";
import { Actions, PanelDialog } from "../../ui/PanelDialog";
import { CopyKey } from "../FirstRun";

type Refused = { code: string; message: string };
const refusedBy = (error: unknown): Refused => error instanceof ApiError ? { code: error.code, message: error.message } : { code: "PAPER_FAILED", message: String(error) };

/** One request at a time: `busy` while it is out, and why the last one was refused. */
function useRequest() {
  const [busy, setBusy] = useState(false), [refused, setRefused] = useState<Refused | null>(null);
  const run = async (work: () => Promise<void>) => {
    setBusy(true);
    setRefused(null);
    try { await work(); } catch (error) { setRefused(refusedBy(error)); } finally { setBusy(false); }
  };
  return { busy, refused, run };
}

const Refusal = ({ refused, children }: { refused: Refused; children?: ReactNode }) => (
  <div role="alert" className="space-y-1 border-l-2 border-fail pl-2 wrap-anywhere">
    <p className="text-fg-muted">{refused.message}</p>
    <p className="font-mono text-small text-fg-faint">{refused.code}</p>
    {children}
  </div>
);

/** How a machine stands: its version and what still runs there, or why it does not answer and since when. */
function standing(m: Machine, now: number): { text: string; ok: boolean } {
  const { value, error, at } = m.paper;
  if (error) return { text: `${error.message}${at !== null ? ` Last answered ${ago(at * 1000, now)} ago.` : ""}`, ok: false };
  if (!value) return { text: "Being read…", ok: true };
  const running = value.runs.filter((r) => ACTIVE.has(r.state)).length;
  return { text: [`Version ${value.start?.version ?? "unknown, earlier than this one"}`, `${plural(running, "Paper run")} going`].join(" · "), ok: true };
}

function Row({ m, now, onRemoved }: { m: Machine; now: number; onRemoved: (name: string, line: string | null) => void }) {
  const { busy, refused, run } = useRequest(), [asked, setAsked] = useState(false), at = standing(m, now);
  const remove = (unread: boolean) => run(async () => onRemoved(m.name, await removeMachine(m.name, unread)));
  return (
    <li className="space-y-1.5 border-b border-line px-3 py-2 last:border-b-0">
      <div className="flex items-start gap-2">
        <div className="min-w-0 flex-1 wrap-anywhere">
          <p className="text-fg"><span className="font-semibold">{m.name}</span>{m.host && <span className="ml-2 font-mono text-small text-fg-muted">{m.host}{m.port !== 22 && `:${m.port}`}</span>}</p>
          <p className={`text-small ${at.ok ? "text-fg-muted" : "text-misses-fg"}`}>{at.text}</p>
        </div>
        <FormButton aria-label={`Check ${m.name}`} disabled={busy} onClick={() => void run(async () => { await readMachine(m.name); })}>{busy && !asked ? "Checking…" : "Check"}</FormButton>
        <FormButton aria-label={`Remove ${m.name}`} disabled={busy} onClick={() => setAsked(true)}>Remove…</FormButton>
      </div>
      {m.fingerprint && <p className="font-mono text-small text-fg-faint wrap-anywhere">{m.fingerprint}</p>}
      {asked && <div className="space-y-2 border-l-2 border-line-strong pl-2">
        <p className="text-fg-muted">This computer forgets {m.name} and deletes its login key. A machine that still has a run is kept.</p>
        <div className="flex gap-2"><FormButton disabled={busy} onClick={() => setAsked(false)}>Keep</FormButton><FormButton primary disabled={busy} onClick={() => void remove(false)}>{busy ? "Removing…" : "Remove"}</FormButton></div>
      </div>}
      {refused && <Refusal refused={refused}>
        {asked && refused.code === "EXEC_MACHINE_UNREAD" && <>
          <p className="text-fg-muted">Runs on it would go on, out of this page's reach.</p>
          <FormButton disabled={busy} onClick={() => void remove(true)}>Remove without checking</FormButton>
        </>}
      </Refusal>}
    </li>
  );
}

/** Registering: the name and address, then the line to run on the host, then what the host printed. The host key this
 *  computer read is not shown before that: it is compared here with the one the host prints, never accepted on sight. */
function Register({ onDone, onBack, close }: { onDone: () => void; onBack: (() => void) | null; close: () => void }) {
  const { busy, refused, run } = useRequest();
  const [name, setName] = useState(""), [host, setHost] = useState(""), [port, setPort] = useState("22");
  const [proposed, setProposed] = useState<Proposed | null>(null), [printed, setPrinted] = useState("");
  if (!proposed) return (
    <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); void run(async () => { setProposed(await proposeMachine({ name: name.trim(), host: host.trim(), port: Number(port) })); }); }}>
      <TextField label="Name" hint="Yours to choose: lower-case letters, digits and hyphens. Runs and requests name the machine by it." value={name} onValue={setName} placeholder="tokyo" maxLength={32} spellCheck={false} autoCapitalize="none" autoFocus />
      <div className="grid grid-cols-[minmax(0,1fr)_80px] gap-3">
        <TextField label="Address" value={host} onValue={setHost} placeholder="203.0.113.7" spellCheck={false} autoCapitalize="none" />
        <TextField label="SSH port" value={port} onValue={setPort} inputMode="numeric" />
      </div>
      <p className="text-small text-fg-faint">The host needs its execution service installed first (deploy/remote/README.md).</p>
      {refused && <Refusal refused={refused} />}
      <Actions close={close} before={onBack && <FormButton disabled={busy} onClick={onBack}>Back</FormButton>}><FormButton primary type="submit" disabled={busy || !name.trim() || !host.trim() || !/^\d{1,5}$/.test(port)}>{busy ? "Reading…" : "Next"}</FormButton></Actions>
    </form>
  );
  return (
    <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); void run(async () => {
      await confirmMachine(proposed.name, printed);
      await readMachine(proposed.name).catch(() => null);
      onDone();
    }); }}>
      <div>
        <FieldLabel>1. Run this on {proposed.host}, signed in as you usually are</FieldLabel>
        <CopyKey text={proposed.line} />
        <p className="mt-1 text-small text-fg-faint">It lets this computer reach the execution service there and nothing else, then prints the host's fingerprint.</p>
      </div>
      <TextField label="2. Paste what it printed" value={printed} onValue={setPrinted} placeholder="256 SHA256:… (ED25519)" spellCheck={false} autoFocus
                 hint="Copy it from the host's own terminal. It is compared with the key that answered this computer at that address." />
      {refused && <Refusal refused={refused} />}
      <Actions close={close} before={<FormButton disabled={busy} onClick={() => setProposed(null)}>Back</FormButton>}><FormButton primary type="submit" disabled={busy || !printed.trim()}>{busy ? "Registering…" : "Compare and register"}</FormButton></Actions>
    </form>
  );
}

function Machines({ page, back }: { page: "list" | "register"; back?: string }) {
  const all = useMachines(), now = useNow(5000), [adding, setAdding] = useState(page === "register"), [removed, setRemoved] = useState<{ name: string; line: string | null } | null>(null);
  const close = () => { machinesDialog.set(null); if (back) startDialog.set(back); };
  return (
    <PanelDialog close={close} title={adding ? "Register a remote machine" : "Remote machines"}
                 note={adding ? "Another computer of yours that runs Paper and Live, reached over SSH." : "Computers of yours that runs can start on, beside this one."}
                 actions={adding ? null : <Actions close={close}><FormButton primary={!all.length} onClick={() => { setRemoved(null); setAdding(true); }}>Register a machine…</FormButton></Actions>}>
      {adding ? <Register close={close} onDone={() => { if (back) close(); else setAdding(false); }} onBack={page === "list" ? () => setAdding(false) : null} /> : <>
        {removed && <div className="space-y-1.5 border-l-2 border-line-strong pl-2">
          <p className="text-fg">{removed.name} is forgotten here.</p>
          {removed.line && <><p className="text-fg-muted">Run this on it to withdraw this computer's login there as well:</p><CopyKey text={removed.line} /></>}
        </div>}
        {all.length ? <ul className="max-h-[50vh] overflow-y-auto rounded-control border border-line-strong bg-island">
          {all.map((m) => <Row key={m.name} m={m} now={now} onRemoved={(name, line) => setRemoved({ name, line })} />)}
        </ul> : <p className="text-fg-muted">None is registered.</p>}
      </>}
    </PanelDialog>
  );
}

/** The registered remote machines: listing, checking, removing and registering them; mounted once in the shell. */
export function MachinesDialog() {
  const open = useAtom(machinesDialog);
  return open && <Machines page={open.page} back={open.back} />;
}
