# Lifecycle bundle of a pool line

A line on the pool replays with `--lifecycle-bundle lifecycle-<its market day>`, so delisted
contracts get Binance's PRE_CLOSE and CLOSE clocks (a runner argument). Before its first
replay, when `evidence_export` refuses that bundle (`UNKNOWN_BUNDLE`), write it yourself, without
asking: `market_lifecycle` with `market_day` and `check` rereads the newest earlier bundle's
notices; each contract it lists `uncovered` with a halt after that bundle's market day needs the
code of its official Binance delisting or relaunch notice (Finding codes, below). A ledger with no lifecycle bundle yet (each new generation) is
refused `LIFECYCLE_INPUT`, `missing` naming every halted contract: first take into `notice_codes`
the codes of the newest earlier line's newest lifecycle bundle, from its notice files'
`binance-<code>.json` paths in `evidence` (`ledger_sql` with `line`), that bundle's market day
standing for the earlier one's above; with no earlier line (`LINE_NOT_FETCHED`), find the code of
every contract `missing` names. Later too, `missing` names each contract
Binance shows delisted whose notice was not read; a spot delisting of its coin may be the notice. Add each to `notice_codes`, check again, then call it without
`check`. The product
sets every clock; one still uncovered keeps the clock its data end gives.

## Finding codes

Binance lists its announcements without a login, 50 a page, newest first:
`https://www.binance.com/bapi/composite/v1/public/cms/article/list/query?type=1&catalogId=161&pageNo=1&pageSize=50`.
Each of `data.catalogs[0].articles` has `title`, `releaseDate` (ms) and `code`, the one
`notice_codes` takes. Read pages 3 s apart; after an HTTP 429 wait minutes, then go on.
`catalogId` 161 is Delisting, from 2022-02 only; 157 (maintenance) and 49 (news, from 2017) hold
token swaps, rebrands and postponements, 49 also earlier delistings; 48 (listings) holds relaunches.
Match titles by the coin near the halt; give a futures delisting title that names no
contract ("Multiple") too: the product reads each text. Never take a clock from the list.
