import { useState } from "react";
import { addBackup } from "../../lib/setupApi";
import { showLedger, useRunningLedger } from "../../state/ledgerPages";
import { FormButton, TextField } from "../../ui/Field";
import { Actions, PanelDialog } from "../../ui/PanelDialog";
import { Failure } from "../FirstRun";
import { useAsk } from "./useAsk";

/** Naming a second backup location for a ledger kept on this computer, a disk of the user's own: an existing directory
 *  under the disks' directory the deployment shares with the ledger. The service checks it and syncs it. */
export function AddBackup({ close }: { close: () => void }) {
  const ledger = useRunningLedger(), media = ledger?.backups?.media ?? null, second = ledger?.backups?.second ?? null;
  const [path, setPath] = useState(second?.path ?? (media ? `${media}/` : ""));
  const { refusal, asking, ask } = useAsk((answer) => { showLedger(answer); close(); });
  return (
    <PanelDialog close={close} actions={media === null ? undefined : null} title="Add a backup location" note="A second copy of the whole ledger, on another disk.">
      <p>Your research exists only on this computer. Its backup every 5 minutes is on the same disk: it brings back a damaged ledger, not a lost disk. A second location on an external disk keeps a copy apart; while the disk is unplugged the first backup goes on, and the copy catches up once it is back.</p>
      {media === null ? (
        <p className="text-fg-muted">This deployment shares no disk directory with the ledger service. Name the directory disks are mounted under (/Volumes on macOS) as TRADE_BACKUP_MEDIA in the deployment's .env, restart it, then come back here.</p>
      ) : (
        <form className="grid gap-3" onSubmit={(e) => { e.preventDefault(); if (path.trim()) void ask(() => addBackup(path)); }}>
          <TextField label="Directory" hint={`An existing directory on a disk under ${media}.`} value={path} onValue={setPath}
            placeholder={`${media}/Disk/trade-backup`} spellCheck={false} autoFocus />
          {refusal && <Failure refusal={refusal} />}
          <Actions close={close}><FormButton primary type="submit" disabled={asking || !path.trim()}>Back up there</FormButton></Actions>
        </form>
      )}
    </PanelDialog>
  );
}
