import { closeLedgerPage, useLedgerPage } from "../../state/ledgerPages";
import { ConnectDoltHub } from "./ConnectDoltHub";

/** Mounted once in App: the ledger's confirmation the address or a button opened. */
export function LedgerPages() {
  const page = useLedgerPage();
  return page === "dolthub" ? <ConnectDoltHub close={closeLedgerPage} /> : null;
}
