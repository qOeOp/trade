import { useEffect, useRef, useState } from "react";
import { AlertDialog, Dialog } from "radix-ui";
import { someOf } from "../../lib/format";
import { runKey, runName, startDefaults, type StartDefaults } from "../../lib/paperApi";
import type { Place } from "../../lib/place";
import { executionPlane } from "../../lib/plane";
import { readMachine, useMachines } from "../../state/machines";
import { RunOn, useRunOn } from "../machines/RunOn";
import { paperHeld, paperUnknown } from "../../model/runSnapshot";
import { useAtom } from "../../state/atom";
import { phoneNow } from "../../state/phone";
import { deleteDialog, refusal, startDialog, startPaper, stopDialog, useLifecycleBusy, usePaperRuns, useStarting } from "../../state/paper";
import { deletePaper, stopPaper } from "../../state/paperRunActions";
import { Contracts } from "../../ui/Contracts";
import { FormButton } from "../../ui/Field";
import { PANEL, SCRIM } from "../../ui/primitives";
import { Skeleton } from "../../ui/Missing";
import { NextSteps } from "../../ui/NextSteps";
import { HeldLine } from "../../ui/Position";

/** "Run paper", asked before every new start: the contracts (the last research replay's to start with) or
 *  the whole universe, to start with when that replay ran on it, both chosen in the contracts' panel; execution is bars and the account the replay default the controller names, so neither is a choice.
 *  A phone focuses nothing as it opens, so its keyboard comes up only for a tap on the contracts. Start waits while
 *  a start could only be refused (machines/RunOn.tsx useRunOn), and a paper refusal is said here, where the modal lets
 *  it be read, not over the page. */
function StartDialog({ candidate }: { candidate: string }) {
  // The last research replay's contracts, those chosen here, and whether the run takes the month's universe whole:
  // this month's pool, which the former are when that replay ran on it (`replayed`).
  const [offered, setOffered] = useState<readonly string[]>([]), [symbols, setSymbols] = useState<readonly string[]>([]);
  const [pool, setPool] = useState(false), [replayed, setReplayed] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState(false), machines = useMachines(), why = useRunOn(candidate);
  // Where it starts: this computer unless it cannot take it now and a machine can; the user's choice stays.
  const [picked, setPicked] = useState<Place | undefined>(undefined), open = [null, ...machines.map((m) => m.name)].find((place) => why(place) === null) ?? null;
  const place = picked === undefined || (picked !== null && !machines.some((m) => m.name === picked)) ? open : picked, elsewhere = useStarting(candidate, place) && !busy;
  const pick = (next: Place) => { setPicked(next); if (next) void readMachine(next).catch(() => null); };
  const [account, setAccount] = useState<StartDefaults["account"] | null>(null);
  const [refused, setRefused] = useState<ReturnType<typeof refusal.get>>(null);
  const blocked = why(place), touched = useRef(false);
  // A paper refusal, this start's or another action's, is taken off the page while the dialog is open: there the
  // modal would cover it until the dialog closes.
  const arrived = useAtom(refusal);
  useEffect(() => { if (arrived) { setRefused(arrived); refusal.set(null); } }, [arrived]);
  useEffect(() => {
    startDefaults(candidate).then(({ symbols: found, pool: replayedPool, outside, stopped, account }) => {
      setAccount(account);
      setOffered(found ?? []); setReplayed(replayedPool);
      if (!touched.current) { setSymbols(found ?? []); setPool(replayedPool); } // a choice made before this arrived stays
      const less = [outside.length && `${outside.length} the current month's universe does not hold (${someOf(outside)})`,
        stopped.length && `${stopped.length} Binance does not trade now (${someOf(stopped)})`].filter(Boolean).join(" and ");
      setNote(!found ? "It has no research replay: name the contracts."
        : `${replayedPool ? "This version's last research replay ran on the pool: this month's pool" : "From this version's last research replay"}${less && `, less ${less}`}.`);
    }).catch(() => setNote("The last research replay could not be read: name the contracts."));
  }, [candidate]);
  const ready = !blocked && (pool || symbols.length > 0), shown = pool && replayed ? offered : symbols;
  const choose = (next: readonly string[], whole = false) => { touched.current = true; setSymbols(next); setPool(whole); };
  const start = async () => {
    setBusy(true);
    setPicked(place);
    setRefused(null);
    const started = await startPaper(candidate, pool ? { universe: "pool" } : { symbols: [...symbols] }, place);
    setBusy(false);
    if (started) startDialog.set(null);
  };
  return (
    <Dialog.Content className={PANEL} onOpenAutoFocus={(e) => { if (phoneNow()) e.preventDefault(); }} onKeyDown={(e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey) && ready && !busy) void start(); }}>
      <Dialog.Title className="text-ui font-semibold">Run paper</Dialog.Title>
      <Dialog.Description className="font-mono text-fg-muted">{candidate}</Dialog.Description>
      {!executionPlane() && <RunOn candidate={candidate} value={place} onChange={pick} disabled={busy} />}
      <div className="space-y-1">
        <div className="flex flex-wrap items-center justify-between gap-x-3">
          <span className="text-fg-muted">Contracts</span>
          <Contracts symbols={shown} from={pool ? "this month's pool" : offered.length ? symbols.join() === offered.join() ? "last research replay" : "changed here" : null}
            edit={{ offered, onChange: choose, whole: pool && !replayed ? "Every member of the current month's universe, as it is when the run starts." : null, lists: [
              { label: "This month's pool", active: pool, onPick: () => choose(offered, true) },
              ...offered.length && !replayed ? [{ label: "Last replay's", active: !pool && symbols.join() === offered.join(), onPick: () => choose(offered) }] : []] }} />
        </div>
        <p className="text-small text-fg-faint">{note ?? <Skeleton className="w-44" />}</p>
      </div>
      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-0.5 text-fg-muted">
        <dt className="text-fg-faint">Execution</dt><dd>One-minute bars, Sandbox fills</dd>
        <dt className="text-fg-faint">Account</dt><dd>{account
          ? `The replay default: ${Number(account.starting_balance_usdt).toLocaleString("en-US")} USDT margin, ${account.leverage}× leverage`
          : note ? "The replay default" : <Skeleton className="w-48" />}</dd>
        <dt className="text-fg-faint">Data</dt><dd>Binance public data, no credential</dd>
      </dl>
      {(refused || blocked) && <div role="alert" className="space-y-1 border-l-2 border-fail pl-2 wrap-anywhere">
        {refused ? <>
          <p className="font-medium text-fg">{refused.title}</p>
          <p className="max-h-56 overflow-y-auto whitespace-pre-wrap text-fg-muted">{refused.message}</p>
          <NextSteps steps={refused.next} />
          <p className="font-mono text-small text-fg-faint">{refused.code}</p>
        </> : <p className="text-fg-muted">{blocked}.</p>}
      </div>}
      <div className="flex justify-end gap-2 pt-1">
        <Dialog.Close asChild><FormButton>Cancel</FormButton></Dialog.Close>
        <FormButton primary icon="run" disabled={!ready || busy || elsewhere} onClick={() => void start()}>{busy || elsewhere ? "Starting…" : place ? `Start on ${place}` : "Start"}</FormButton>
      </div>
    </Dialog.Content>
  );
}

/** The dialogs a paper start, stop or delete asks first; mounted once in the shell. */
export function PaperDialogs() {
  const candidate = useAtom(startDialog);
  const run = useAtom(stopDialog), listing = usePaperRuns();
  // What the run holds as the listing last says, not as it stood when the dialog opened.
  const shown = run && (listing?.runs.find((r) => runKey(r) === runKey(run)) ?? run), held = shown ? paperHeld(shown) : [];
  const doomed = useAtom(deleteDialog), locked = useLifecycleBusy("Delete", { run: doomed ? runKey(doomed) : undefined });
  return (
    <>
      <Dialog.Root open={candidate !== null} onOpenChange={(open) => { if (!open) startDialog.set(null); }}>
        <Dialog.Portal>
          <Dialog.Overlay className={SCRIM} />
          {candidate && <StartDialog key={candidate} candidate={candidate} />}
        </Dialog.Portal>
      </Dialog.Root>
      <AlertDialog.Root open={run !== null} onOpenChange={(open) => { if (!open) stopDialog.set(null); }}>
        <AlertDialog.Portal>
          <AlertDialog.Overlay className={SCRIM} />
          <AlertDialog.Content className={PANEL}>
            <AlertDialog.Title className="text-ui font-semibold">Stop paper?</AlertDialog.Title>
            <AlertDialog.Description className="text-fg-muted">
              <span className="font-mono text-fg">{run?.candidate}</span> · {run && runName(run)}. Its working orders are
              cancelled; then the run ends and is sealed into the ledger. Open positions remain recorded at their last
              observed price; stopping does not create a closing fill. A sealed run cannot be resumed.
            </AlertDialog.Description>
            <section aria-label="Open positions" className="space-y-1 border-l-2 border-line-strong pl-2">
              {held.length ? <>
                <p className="flex text-small text-fg-faint"><span>Open now</span><span className="ml-auto">Unrealised P&L</span></p>
                {held.map((h) => <HeldLine key={h.key} held={h} />)}
              </> : <p className="text-dense text-fg-muted">{shown && paperUnknown(shown) ? "What it holds is unknown: the run has no readable account snapshot" : "Currently flat"}</p>}
            </section>
            <div className="flex justify-end gap-2 pt-1">
              <AlertDialog.Cancel asChild><FormButton>Cancel</FormButton></AlertDialog.Cancel>
              <AlertDialog.Action asChild>
                <FormButton primary icon="stop" onClick={() => { if (run) void stopPaper(run); }}>Stop</FormButton>
              </AlertDialog.Action>
            </div>
          </AlertDialog.Content>
        </AlertDialog.Portal>
      </AlertDialog.Root>
      <AlertDialog.Root open={doomed !== null} onOpenChange={(open) => { if (!open) deleteDialog.set(null); }}>
        <AlertDialog.Portal>
          <AlertDialog.Overlay className={SCRIM} />
          <AlertDialog.Content className={PANEL}>
            <AlertDialog.Title className="text-ui font-semibold">Delete run?</AlertDialog.Title>
            <AlertDialog.Description className="text-fg-muted">
              <span className="font-mono text-fg">{doomed?.candidate}</span> · {doomed && runName(doomed)}. Its declaration and
              sealed results are removed from the Paper database and this panel; you can't undo this here. Earlier
              Paper database versions and its backup keep them.
            </AlertDialog.Description>
            {locked && <p role="alert" className="border-l-2 border-fail pl-2 text-fg-muted wrap-anywhere">{locked}.</p>}
            <div className="flex justify-end gap-2 pt-1">
              <AlertDialog.Cancel asChild><FormButton>Cancel</FormButton></AlertDialog.Cancel>
              <AlertDialog.Action asChild>
                <FormButton primary icon="delete" disabled={locked !== null} onClick={() => { if (doomed) void deletePaper(doomed); }}>Delete</FormButton>
              </AlertDialog.Action>
            </div>
          </AlertDialog.Content>
        </AlertDialog.Portal>
      </AlertDialog.Root>
    </>
  );
}
