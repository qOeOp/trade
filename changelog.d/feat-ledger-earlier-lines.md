`ledger sql --line v0.<minor>` (and the MCP service's `ledger_sql` with `line`) reads an earlier version line's ledger:
the head of its archive branch on the ledger's DoltHub copy, which the ledger service now fetches at its rounds as
read-only refs (`refs/remotes/lines/<line>`, not origin's tracked branches). Its schema is that line's own and is not
checked. A ledger kept only on this computer has no archive branches yet.
