# Lifecycle bundle of a pool line

A line on the pool replays with `--lifecycle-bundle lifecycle-<its market day>`, so delisted
contracts get Binance's PRE_CLOSE and CLOSE clocks (a runner argument). Before its first
replay, when `evidence_export` refuses that bundle (`UNKNOWN_BUNDLE`), write it yourself, without
asking: `market_lifecycle` with `market_day` and `check` rereads the newest earlier bundle's
notices; each contract it lists `uncovered` with a halt after that bundle's market day needs the
code of its official Binance delisting or relaunch notice (any site may help find a code; the
product reads only Binance's). A ledger with no lifecycle bundle yet (each new generation) is
refused `LIFECYCLE_INPUT`, `missing` naming every halted contract: first take into `notice_codes`
the codes of the newest earlier line's newest lifecycle bundle, from its notice files'
`binance-<code>.json` paths in `evidence` (`ledger_sql` with `line`), that bundle's market day
standing for the earlier one's above; with no earlier line (`LINE_NOT_FETCHED`), every contract
`missing` names needs its notice's code. Later too, `missing` names each contract
Binance shows delisted whose notice was not read; a spot delisting of its coin may be the notice. Add each to `notice_codes`, check again, then call it without
`check`. The product
sets every clock; one still uncovered keeps the clock its data end gives.
