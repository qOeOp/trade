import { Icon } from "../../icons/Icon";
import { dateTime } from "../../lib/time";
import { openLedgerPage, useRunningLedger } from "../../state/ledgerPages";
import { useTimeZone } from "../../state/timeZone";
import { Pressable } from "../../ui/primitives";
import { Tip } from "../../ui/Tip";

/** The status bar's line for a ledger kept on this computer (docs/plans/product-distribution-20261208.zh.md §4.5):
 *  with no second backup location, that the research exists only here, and a button to add one; with one out of
 *  reach (an unplugged disk), when it last synced. Gone once the ledger is published or its second copy is in step. */
export function BackupStatus() {
  const ledger = useRunningLedger(), zone = useTimeZone();
  const backups = ledger?.local ? ledger.backups : null;
  if (!backups || backups.second?.available) return null;
  const at = (iso: string | null) => iso ? dateTime(Date.parse(iso), zone, "minute") : "never";
  const said = backups.second
    ? { short: `Second backup out of reach · last synced ${at(backups.second.synced_at)}`,
      long: `${backups.second.path} is not reachable (an unplugged disk, say). The backup on this computer goes on (last ${at(backups.first.synced_at)}); the second one catches up once it is back.` }
    : { short: "Your research exists only on this computer",
      long: `The ledger is not published and its backup (last ${at(backups.first.synced_at)}) is on this same disk: it survives a mistake, not a lost disk.` };
  return (
    <span className="flex min-w-0 items-center gap-1.5 text-fg-muted">
      <Tip content={said.long} side="top">
        <span role="status" className="flex min-w-0 items-center gap-1.5"><Icon name="warning" size={12} tone="misses" /><span className="truncate">{said.short}</span></span>
      </Tip>
      {!backups.second && <Pressable onClick={() => openLedgerPage("backup")} className="shrink-0 rounded-control px-1.5 text-fg hover:bg-hover">Add a backup location</Pressable>}
    </span>
  );
}
