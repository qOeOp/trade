import { useState } from "react";
import { Dialog } from "radix-ui";
import { addBackup, type SetupRefusal } from "../../lib/setupApi";
import { showLedger, useRunningLedger } from "../../state/ledgerPages";
import { FormButton, TextField } from "../../ui/Field";
import { PANEL, SCRIM } from "../../ui/primitives";
import { Failure } from "../FirstRun";

/** Naming a second backup location for a ledger kept on this computer, a disk of the user's own: an existing directory
 *  under the disks' directory the deployment shares with the ledger. The service checks it and syncs it. */
export function AddBackup({ close }: { close: () => void }) {
  const ledger = useRunningLedger(), media = ledger?.backups?.media ?? null, second = ledger?.backups?.second ?? null;
  const [path, setPath] = useState(second?.path ?? (media ? `${media}/` : ""));
  const [refusal, setRefusal] = useState<SetupRefusal | null>(null);
  const [asking, setAsking] = useState(false);
  const add = async () => {
    setAsking(true);
    const answer = await addBackup(path);
    setAsking(false);
    if ("code" in answer) setRefusal(answer); else { showLedger(answer); close(); }
  };
  return (
    <Dialog.Root open onOpenChange={(next) => { if (!next) close(); }}>
      <Dialog.Portal>
        <Dialog.Overlay className={SCRIM} />
        <Dialog.Content className={PANEL}>
          <div>
            <Dialog.Title className="text-ui font-semibold">Add a backup location</Dialog.Title>
            <Dialog.Description className="text-fg-muted">A second copy of the whole ledger, on another disk.</Dialog.Description>
          </div>
          <p>Your research exists only on this computer. Its backup every 5 minutes is on the same disk: it survives a mistake, not a lost disk. A second location on an external disk keeps a copy apart; while the disk is unplugged the first backup goes on, and the copy catches up once it is back.</p>
          {media === null ? (
            <p className="text-fg-muted">This deployment shares no disk directory with the ledger service. Name the directory disks are mounted under (/Volumes on macOS) as TRADE_BACKUP_MEDIA in the deployment's .env, restart it, then come back here.</p>
          ) : (
            <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); if (path.trim()) void add(); }}>
              <TextField label="Directory" hint={`An existing directory on a disk under ${media}.`} value={path} onValue={setPath}
                placeholder={`${media}/Disk/trade-backup`} spellCheck={false} autoFocus />
              {refusal && <Failure refusal={refusal} />}
              <div><FormButton primary type="submit" disabled={asking || !path.trim()}>Back up there</FormButton></div>
            </form>
          )}
          <div className="flex justify-end pt-1"><FormButton onClick={close}>Close</FormButton></div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
