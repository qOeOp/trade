import { closeLedgerPage, useLedgerPage } from "../../state/ledgerPages";
import { AddBackup } from "./AddBackup";
import { ConnectDoltHub } from "./ConnectDoltHub";

/** Mounted once in App: the ledger's confirmation the address or a button opened. */
export function LedgerPages() {
  const page = useLedgerPage();
  if (page === "dolthub") return <ConnectDoltHub close={closeLedgerPage} />;
  return page === "backup" ? <AddBackup close={closeLedgerPage} /> : null;
}
