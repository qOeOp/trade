# Live execution

`python -m engine.live` is a separate, credential-bearing Binance USD-M entry point. It does not use the Paper Sandbox
account, delayed callbacks, fee model, funding adjustments or checkpoint protocol. It uses a private execution directory and
never writes an execution into the research ledger or Paper database.

A run is prepared, started and reconciled only from the Live page, through the paired control
([Live on this host](../deploy/remote/README.md#live-on-this-host)), with a credential saved there; or from the workstation's
Live page over SSH, on a registered machine whose control only executes
([Live that only executes](../deploy/remote/README.md#live-that-only-executes)); or, for Binance Demo Trading only, through a
workstation's Demo-only control ([Demo on a workstation](#demo-on-a-workstation)). A workstation starts no run on the real
account itself: its Live page offers the registered machines only, each with its state and whether its slot is free. Every
effect requires the release's own control snapshot and current release authority, and all installed keys share one durable
run/reconcile slot. Missing installation metadata does not enable standalone execution.
`python -m cli.main live status|logs|stop` takes the canonical `--root` and a run ID: `status` and `logs` only observe, `stop`
only requests STOP.

Design rationale, history and dated decisions:
[`docs/plans/live-readme-rationale-20261214.zh.md`](../docs/plans/live-readme-rationale-20261214.zh.md). How to write a
candidate that runs in Live: `.agents/skills/research-round/references/live-candidate.md`.

## Preparing and starting a run

The page chooses the candidate version, its contracts (default: its last research replay's, or this month's whole pool when that replayed the pool) and leverage (default: that replay's, or 3× without one). A run trades each
contract with its own instance of the source, as a replay does: each has its own strategy ID (`LIVE-<run>-<coin>`) and orders
only on its own contract (`ORDER_RULE`); instances coordinate legs through state the source shares between them
([design](../docs/plans/cross-line-fusion-20261111.zh.md) §5–§7).

**Preparation** reads the candidate at the research ledger's head, which becomes the run's `research_at`, and writes
everything under `staging/<run_id>` before renaming it into `runs/` whole. Live runs only the candidate's own source at that
commit; there is no adapted file. **Check account** (`preflight`) queries the account and applies the checks `start` will
repeat, before any account slot is taken. **Start** takes the run's `source_sha256` as the confirmation and repeats them.

| Check | Refusal |
|---|---|
| the candidate exists at that commit and its source loads | `LIVE_SOURCE_MISSING` |
| the market directory gives the contracts' membership, frozen in the run's inputs | `LIVE_UNIVERSE` |
| its closing history test, read at `research_at`, passes the closing rule (`report.history.require_unfalsified`) | `LIVE_CANDIDATE_FALSIFIED` when it fails; `LIVE_HISTORY_UNDECIDED` when it has not decided (no history test, a verdict missing a reading, a line opened before the rule) |
| the source hash is still the prepared one | `LIVE_IDENTITY_CHANGED` |
| **replay evidence**: a passed sealed run of that exact source, or a completed audited `replay explore` whose window lies inside a research trial's, on exactly the run's symbols in `bars` at the run's leverage, on Live's replay code (else through `replay reproduce`); or a passed replay at the wallet (below) | `LIVE_EVIDENCE_MISSING`, at start; an account check without evidence first keeps the wallet it read, then refuses the same |
| one such replay started within 10% of the USDT wallet observed | `LIVE_EVIDENCE_BALANCE` |
| **Paper reconciliation**, at a run's first start only (Gate A, `live/reconcile.py`, [plan](../docs/plans/paper-parity-gates-20261207.zh.md)) | `LIVE_PAPER_UNRECONCILED`, with the reason |
| the key's own permissions, read from `api.binance.com` before a `preflight` or `start` of a live run | `LIVE_KEY_WITHDRAWAL` (it can withdraw), `LIVE_KEY_IP_UNRESTRICTED`, `LIVE_KEY_UNVERIFIED` (unclear answer or failed read) |
| the runner's clock against the venue's: at most 1000 ms ahead and 2500 ms behind | `LIVE_CLOCK`; an answer without a usable server time `LIVE_ACCOUNT_RESPONSE` |
| the account read is at most 30 seconds old when judged | `LIVE_OBSERVATION_STALE` |

- **Replay at wallet** on the launch page makes that evidence: the control replays the newest passed sealed run of the
  source, whichever environment it ran in, over its own window in `bars`, on the Live run's contracts at the market's
  latest day, from the wallet the account check read, on the execution image (`live/wallet_replay.py`). That run is one
  of its research or its closing test, and only a candidate the closing test judged passing is replayed, its line closed
  or not. A contract that only listed after that window has no bar in it and takes no part in the replay. A source that
  subscribes to trades fails it (`TRADES_NOT_SERVED`), as it would in Live. The replay shows that this image trades
  these contracts from this wallet: change or choose no strategy by it. Nothing is stored but the passed attempt's
  `evidence` entry in the manifest of the run prepared after it: a run prepared without evidence is prepared again.
- **Gate A** needs a sealed Paper run whose status is `complete`, of the same `source_sha256` on the same contract set and
  Live's replay code, not held after an interruption, whose `paper compare` on the archive (never the preliminary REST minutes)
  has at least one order group that agrees with its replay, no group of cause `unexplained`, no look-ahead suspect and no
  unexplained equity minute, over a window crossing two UTC day boundaries, each with ten minutes after it. Leverage need not
  match. The first ask starts the comparison; a run the market does not cover yet is compared again an hour later.
- **The account** must be flat, in Hedge and Multi-assets mode, and every contract CROSS, at the declared leverage, without
  automatic margin addition and with Binance status `TRADING`. The USDT wallet cash and the available balance must each cover
  the cash floor, 85% of the USDT wallet at the run's first arming (a start again keeps it); other collateral is not an entry allowance. The venue's leverage is observed, never
  changed. CROSS does not isolate this budget from the rest of the account.
- **The host's memory**: a runner's limit is Paper's for as many contracts (`runtime.container.runner_mib`: 512 MiB and 8 MiB a
  contract, so 4672 MiB for 513; a source whose `WARMUP` declares more than 682 klines a contract takes 4 MiB and 6 KiB a kline
  for each), at least 2 GiB. An account check and a first start are refused `LIVE_MEMORY` before the account
  slot, the key and any order when the host's available memory, less what other running Paper and Live containers may still
  grow to their limits, does not hold that and the egress's 256 MiB, and for a run prepared with less than its contracts take
  (`live/host.py require_room`). A started run that was
  interrupted is started again without this check: it may hold a position.
- Credentials are mounted only into the Live runner, not placed in argv or Docker environment.

**A request sent twice runs once.** Every page action carries a request ID, kept in the effect's own rows. When the page gets
no reply it offers **Send again**, which sends the same request: a published preparation is returned as it is, a launch whose
`launch_requested` row exists is not made again, and a save cut short finishes. The same ID naming another operation is
`LIVE_REQUEST_CONFLICT`. `launch_requested` is fsynced before `docker run` under a deterministic container name; while that
container cannot be found, no new launch of the run is made, the control's own restart included (`LIVE_DOCKER_UNAVAILABLE`),
and STOP stays available. One case is settled at once: `docker run` answered an error, and Docker says there is no such
container, or one created and never started, which is removed (`launch_never_ran`). The run is then as it was before: a first
start gives the account and its network back and can be asked again, by the same request too, with its Paper check and
passphrase; an interrupted run is started again,
within the control's restarts an hour. After a timeout, or while Docker does not answer, the runner may be alive and the
account stays held; so it does where the disk is too full to write that row.

**Native settings.** The execution client and the source run native `HEDGING` with `use_position_ids=False` (virtual
positions, one per entry order, on the account's LONG and SHORT sides) and UUID client order IDs; allocation, initialization
and registration must preserve each instance's strategy identity and those settings. Native managed stop is disabled, and
native market exits must be reduce-only. Order commands remain closed until a fresh account observation after native startup
passes admission; late results after STOP or the 30-second deadline cannot dispatch an entry.

## Orders and entry admission

Orders follow the [shared order rules](../engine/README.md#subscriptions-orders-and-stop-coverage); Binance refuses linked
OCO/OTO lists, which the rules exclude everywhere. Live adds custody on top. Each entry waits, in order, for a fresh
account read begun after it was submitted, and is then checked for its expiry, the native cache, the connection, STOP, persistence, the source's Running
state and the cash budget before the native submit:

- a USDT wallet of at least the cash floor. The floor is no size limit: a source sizing from equity stays admitted however its
  equity grows, up to **3 times equity** (`engine.order_rules.ENTRY_EQUITY_MULTIPLE`), measured against the native portfolio
  equity and against replay's equity (USDT wallet plus unrealized result) in that read. An entry above the cash needs the
  venue's leverage set high enough. It is no loss guarantee;
- the status, terms and minimum size of the entry's own contract;
- Binance's positions and working orders equal to the native cache's, contract by contract and side by side. A difference is
  read again (`entry_reread`; with empty `positions`, working orders caused it, in its `observation`), since an order that is
  filling differs for a moment. One that two reads in a row find, the same sizes on a leg or the same order, refuses the
  entry (`LIVE_CONNECTION_UNVERIFIED`; below, where Binance only holds less), as do two differing reads of which one shows an order of the run that
  the cache holds as ended, and any difference in the fifth read (`ENTRY_READS`). When all that is found is a position or an order that is not the run's, the
  entry is denied alone ([below](#what-is-not-the-runs)).

Entries decided at one bar's close share a read and go out together, so the account is not read again between them; the first to be
submitted starts a read at once and usually goes alone, the others about a second later. A fill or a cancel that the read does not
show makes all of them wait for a new one. One read releases at most 3 entries (`GROUP`), and whether one of them was refused is
known only once those have left. Where entries fill at once and the strategy submits each stop in the fill's callback, a connection
lost while the stops are on the way leaves at most those 3 without one; entries that rest can fill together, however they left. The next read begins:

- for up to 3 more, once each entry sent is answered and what filled has its stop confirmed by Binance; an entry that rests holds nothing back;
- for one, while a fill waits for its strategy to submit the stop (it has a minute): a strategy that submits it in the fill's callback gets the faster pace, no other loses an entry by waiting;
- not at all while Binance has not answered an entry or a stop. An order without an answer for 10 seconds closes the gate, as before (below).

Entries decided on no bar read one by one, each read begun once the entry before is answered.

An entry refused at any of these steps, an account read over 30 seconds old when judged (the host slept) included, ends the run, but for the cases below: each entry not yet sent is
journaled (`entry_refused`), and the run is marked failed and takes the STOP path (`entry_admission_failed`). One that fails
only the clock is denied natively and the run goes on (`entry_denied`, `entry_clock_skew`); a read with no
usable server time is an incomplete one (below); one whose read finds its contract not `TRADING` is denied natively too, and only that contract closes
(`contract_status`). One left too little time by its expiry or its hold is denied alone as well (`entry_hold_expired`; GTD, below).
No order is sent again, no order event is fabricated and no dispatch queue persisted.

These are denied alone as well, and you get a notice (at most one a minute for each cause): the strategy misses the entry, so long and
short may be uneven for a time.

- `entry_account_incomplete`: Binance's answer to the entry's account read was incomplete (`LIVE_ACCOUNT_RESPONSE`).
- `entry_position_smaller`: Binance holds less of the run's positions, as after a stop it did not hear of. Entries close (`unverified`) until
  two reads agree, and working ones are canceled. Binance holding more on any leg, or an order of the run there that it
  holds as ended, still ends the run; a stop of the run missing there does not. An
  account that holds nothing at all ends it as `venue_flat`.
- `entry_equity_fell`: the open positions' loss since the entry's submit took it past 3 times equity. It fits with their result at
  the submit; one that does not, because of more exposure or a smaller wallet, still ends the run.
- `entry_margin_insufficient`: the account's free margin does not cover the entry. The limit of 3 times equity is for each contract, so
  entries on several contracts can need more together. Nautilus denies one before it is sent (it asks a fixed 10% of the order's
  value, whatever the leverage; the source gets `OrderDenied`), or Binance refuses it (`-2019`, at the account's leverage; the source gets
  `OrderRejected`). The reason is in `reason`. Another entry the source sends in answer goes through the same checks. A
  stop or a close refused so still ends the run. So does a stop order that enters (STOP_MARKET, STOP_LIMIT) once it has triggered:
  Binance checks its margin only then, and what reaches the run (`REJECTED`) does not say why.
- `entry_trigger_passed`, `entry_would_trade`: the price moved in the seconds before the order reached Binance, past the trigger of a
  stop entry (`-2021`, `-4142`) or so far that a post-only entry would trade at once (`-5022`). The source gets `OrderRejected`. A
  stop of a position refused so still ends the run, and so does a refusal of which only `REJECTED` is known. **A replay differs**: it
  fills such a stop entry, at once when its trigger is passed as it is submitted and else in the bar that reaches it, and it holds
  such a post-only entry until its price is met. `live compare` names the difference `entry_gate`. If the replay's never fills,
  the two agree on that entry, and a trade the source then makes in one of them alone stays `unexplained`. A post-only entry that
  would trade as it is submitted is rejected in a replay too, and fails it.
- `entry_price_outside_band` (`-4016`, `-4024`), `entry_counterparty_outside_band` (`-4131`), `entry_over_position_limit` (`-2027`),
  `entry_under_minimum` (`-4164`): Binance refused the entry for one of these reasons (the table below). The source gets `OrderRejected`. A
  stop or a close refused so still ends the run, as does any other code: one about the key, the account or its modes, and an unknown one.
- `entry_wallet_low`, `entry_minimum_too_large`: the account is too small for the entry. The USDT wallet is under 85% of what the run
  first started with, while open gains keep equity above the brake line; or the contract's smallest order is worth more than 3 times
  equity. The same read is judged by the drawdown brake first: at its line the run closes everything, as before. Whatever else of
  the read ended the run still does, such as an entry over 3 times equity for another reason. While the wallet
  stays low every entry is denied, and the old positions stay open with their stops. A start still refuses both. `live compare` names a
  difference from any of these `entry_gate`, as for the others; `entry_denied` in the run's events says which one it was.

An entry whose own account read fails within its 30 seconds (`LIVE_ACCOUNT_UNAVAILABLE`: Binance answers an HTTP error or
refuses the connection; a 5xx, a 429 or a lost connection is tried three times), or has not ended by then
(`LIVE_OBSERVATION_STALE`: Binance answers late or not at all), is denied natively as well, never sent, and the
run goes on (`entry_denied`, `entry_account_unavailable`; the source's `OrderDenied` names the failure). The entries behind it
wait for a new read, so a long outage denies them one by one, and an error that lasts, such as a key Binance no longer
takes, every one. During a ban with more than five seconds left they are denied without a request; one with less left is
waited out before the read and Nautilus's own account refresh for the entry are sent. When the read succeeds only on
a later attempt, the refresh is asked for once more and the entry is sent a second later. An entry whose GTD or hold time
leaves no room for either is sent without the wait. Open positions keep
their stops at Binance, and with one open the drawdown brake still ends the run after 60 seconds without an account read.
Nautilus sends a failed read of its own of the account, orders, positions or trades again once, after 20 seconds, so that the
repeats leave stops and closes room in Binance's request weight. Each such failure makes a start 20 seconds longer; the start
fails if the second try fails too, connecting takes 60 seconds or reconciling 45. Its first reads, of the instruments,
are repeated after 1, 2 and 4 seconds, so an outage of some ten seconds from there fails it too. A first start that fails so ends the
run unless it could not connect; that one, as a start again, is given back ([Restarts](#restarts)), but not when the native cache does not load or a position cannot be
reconciled: those do not pass by themselves.

Binance gives an IP 2,400 request weight a minute and past it refuses every request, closes and stops too. Every account read
brings back what the IP has used, other runs and Nautilus's own checks included. While too little would be left, an entry's
read, and a start's reads of commissions, wait for Binance's next minute; no other read does. If a GTD or held entry among
those waiting cannot wait that long, the first is read and sent as if there were room. A run alone on its IP does not wait: it
knows another Live run, an idle one too, by what Binance counts beside its own reads, within a few minutes of its start.
Other traffic on the IP, such as an open Live page, makes it wait too. **Two Live runs behind one IP should not start or
rebalance in the same minute**: when each entry took a read of its own, the last of ten each went out about three minutes after the close. The limit can
still be passed by a run that starts while another sends its entries, by two that stop in the minute of their entries, by three,
by two whose entries cannot wait, and by two that read `premium_index` or `index_price` of 200 contracts or more each.

An entry decided while another bar's entry on the same contract still waits is denied natively and the run goes on
(`entry_denied`, `entry_while_another_waits`): the native cache does not show the source the waiting one, so a source that asks
whether it is flat would enter twice. Entries decided on no bar count as another decision from 30 seconds apart. Exits, stops
and other contracts go on. A 1-minute and a 5-minute bar that close together are two. The waiting entry itself goes out unchanged, which can be a minute or more after its decision; a
limit entry's price still bounds it.

**GTD.** Binance keeps an expiry to the second and refuses one less than 600 seconds ahead. The order rules require a whole
second at least 605 seconds after the strategy submits it, on all three paths; Live sends it only with more than 601 seconds
left by Binance's clock, one for its way there, so the other 4 are the account check's. Entries decided on no bar are sent one
after another, about 13 a minute, and those of one close 3 about every 2.5 seconds; one that has 601 seconds or less left before its turn is denied natively, never sent, and the run goes on (`entry_denied`,
`entry_hold_expired`): give the entries of many contracts a longer life. The order can end up to a second early, or late in
extreme markets, and may come back `CANCELED`, not `EXPIRED`. A stop placed GTD (a STOP_LIMIT) stops protecting when it ends.

**A late answer of the run's own Redis** (`storage_late`, `storage_answered`) holds entries; it does not end the run. Redis keeps the native
cache and confirms each write once it is on the disk, so a disk that stalls delays every answer. From the first check
without an answer within a second, no entry is sent and none is refused for it: those submitted or waiting are held
(`entry_held`) and go out, those of one close sharing account reads as above, once Redis confirms a write again, past the source's next bar
if need be. Reductions, stops, closes and STOP go on; no comparison is judged, a start admits no source, and the run ends clean
only after the answer. 30 seconds without one end the run (`persistence_failure`), as do at once a Redis that exited, a
write it refused or could not save, and a changed `appendfsync`. When answers keep coming late, so that
entries waited a minute and none was sent or denied, the first is denied natively (`entry_hold_expired`), and so is a GTD entry that
has too little time left.

Reductions require the position to be the instance's own, on the run's account and the instance's contract. Live does not
claim hostile-code isolation for the source.

### Entries denied alone

Each is denied natively and never sent, but for one Binance refuses (those with a code below) and one that never arrived (`entry_never_arrived`, of which its source hears nothing); its source is told (`OrderDenied`), and the run goes on. `entry_denied` names it in `detail`:

| Detail | When |
|---|---|
| `entry_account_unavailable` | its own account read failed or did not end within 30 seconds |
| `entry_account_incomplete` | Binance's answer to its account read was incomplete |
| `entry_position_smaller` | Binance holds less of the run's positions than the native cache |
| `entry_equity_fell` | the open positions' loss since its submit took it past 3 times equity |
| `entry_margin_insufficient` | the free margin does not cover it: Nautilus denied it, or Binance refused it (`-2019`; its source gets `OrderRejected`) |
| `entry_trigger_passed` | Binance refused a stop entry, since the price had passed its trigger (`-2021`, `-4142`; `OrderRejected`) |
| `entry_would_trade` | Binance refused a post-only entry, since it would have traded at once (`-5022`; `OrderRejected`) |
| `entry_never_arrived` | it was sent, and Binance holds no such order: proven twice, a minute apart (`engine/live_absent.py`) |
| `entry_over_with_lost` | it passes 3 times equity only because an entry of its contract that never arrived (`entry_never_arrived`) still counts |
| `entry_price_outside_band` | Binance refused it: its limit price is above the contract's band (`-4016`) or below it (`-4024`; `OrderRejected`) |
| `entry_counterparty_outside_band` | Binance refused it: the best opposite price is outside the contract's band (`-4131`; `OrderRejected`) |
| `entry_over_position_limit` | Binance refused it: more than the account's leverage allows on the contract (`-2027`; `OrderRejected`) |
| `entry_under_minimum` | Binance refused it: less than the contract's minimum notional (`-4164`; `OrderRejected`) |
| `entry_wallet_low` | the USDT wallet is under the cash floor, 85% of the first one, and equity is above the brake line |
| `entry_minimum_too_large` | the contract's minimum order is over 3 times equity, and equity is above the brake line |
| `entry_clock_skew` | its account read found only the clock over its limit |
| `entry_hold_expired` | too little time was left for it: by its GTD expiry, by its 60 seconds, or because Redis kept answering late |
| `entry_hold_bar` | it was held, and another bar of the type it was decided on came |
| `entry_while_another_waits` | another bar's entry on the same contract still waits |
| `entry_during_market_exit` | its source is closing everything (`market_exit`) |
| `entry_while_interrupted` | the run is being interrupted, to start again |
| `entry_outside_membership` | its contract is outside the universe now, or Binance has scheduled its delisting |
| `entry_before_first_data` | it was decided on no bar before the start's first data was complete |
| `entry_while_contract_not_trading` | its contract is not `TRADING`, or trades again and has not delivered its first data |
| `contract_status` | the same, for an entry that already waited when the contract stopped trading |
| `entry_terms_changed` | Binance made its contract's tick finer, or lowered its minimum notional, since this start loaded them |
| `entry_while_foreign` | the account holds a position or an order that is not the run's ([below](#what-is-not-the-runs)) |
| `foreign` | the same, for an entry that already waited, or whose own account read found it |
| `entry_while_bars_missing` | a bar is missing and the run holds a position |
| `bars_missing` | it already waited when a bar was missed, with a position or without |

## Lost connections and missing bars

A lost connection closes entries; it does not end the run (`engine/live_connection.py`,
[design](../docs/plans/live-continuous-operation-design-20261110.zh.md) §3.2). Any Binance socket that goes down closes the
entry gate; reductions, cancels and closes go on over REST, and exchange stops stay at Binance.

| While the gate is closed | What happens |
|---|---|
| a working entry | one native cancel; it can still fill if the cancel loses the race, and its source protects it as usual |
| an entry submitted or still waiting for its account check | held unsent (`entry_held`). It is sent once, unchanged, if the gate reopens within 60 seconds of its decision (for GTD, with more than 601 seconds left) and before the source receives another bar of the type it decided on (`entry_released`). Otherwise it alone is denied natively, before that bar reaches the source, and the run goes on (`entry_denied`, `entry_hold_expired` or `entry_hold_bar`). Reopening takes about 40 seconds, so a drop of a few seconds just after a decision usually still lets them go; those that do not get out before the next bar are lost, and a source that enters only at a rebalance is without them until the next |
| a held entry its source cancels | never sent; the run goes on |
| an entry submitted during the source's own market exit | denied natively (`entry_during_market_exit`); the run goes on |
| the gate closed for a reason no check clears | entries are refused at once, held ones included, and the run ends, except after a missing bar, for a contract not trading or for what is not the run's (below) |
| an entry that should be denied but cannot be (already in the native cache, submitted from within a denial's callbacks, or the denial fails) | refused, and the run ends |

**Reopening** needs every socket back, two comparisons of a REST read with the native cache at least 30 seconds apart that
both agree (each instance's positions per side and open orders by venue ID, the account modes, nothing on a symbol outside the
run), and a live bar since the reconnect or, while no kline due by then is missing, a mark price since it from every contract
that trades. The entries so sent were decided on bars received before the drop; whether the next ones come is not known yet.
The comparison also runs every five minutes while entries are open; two disagreeing reads in a row close them, or three when
the first two are about different contracts only (after such two, an agreeing read is followed by another ten seconds later,
not five minutes). An order of the run that Binance still works though the cache holds it as ended is canceled with every order on
its contract, and entries then stay closed for the run, as after changed account modes.

<a id="what-is-not-the-runs"></a>
**What is not the run's** (`foreign`): a position or an open order on a contract outside the run, or an order on one of its contracts that the
cache does not hold at all, such as one placed by hand. Entries close on every contract, working ones are withdrawn and each new one is
denied alone, with a position held or none. The run touches nothing of it, and its own stops and exits go on. As before, a run whose last
account read still finds it ends `unresolved` (`LIVE_ACCOUNT_NOT_FLAT`). It is read again each
minute; once two reads agree, entries reopen. You are told at once, then each hour while it is there. Until it is gone the run only
reduces, so long and short may be uneven ([decision](../docs/plans/live-entry-hold-20261113.zh.md)). This holds only while the run's own
positions match Binance's: when two reads in a row differ, the next entry ends the run as before. So does a position by hand on a
contract of the run, as Binance keeps one position for each side of a contract. A first start still needs a flat account, and so does a start
again that is to trade.

**A kline Binance did not push** by 15 seconds after its close is read once from its REST (`engine/live_refetch.py`,
`klines_fetched` with the bar types read and those `unread`) and reaches the source in the same order as a pushed one, with its
trades and taker buys if the source follows them. All that are missing at a close are read or, when they do not fit the
request budget, during a ban or while entries are closed, as after a dropped connection, none; never two closes of a kline in a
row. A run whose source has registered a Nautilus indicator reads none: a push that still came would count in it twice. `live compare` counts one as received late. What is not read within the minute is missing:

**A missing external bar** on any contract is not made up. A longer kline that has not come a minute after its close is
missing before the source decides on that close (`kline_missing`, a row each), and the first kline after a start is checked
against the warm-up's end; a contract Binance does not list as trading, or whose minutes stopped too, has none to miss. Entries on every contract close and working ones are withdrawn; a
position keeps its instance and exits, and entries meanwhile are denied natively. While the run holds no position no instance
sees a further bar, nor a funding update, fed row or timer of its own that waited for one. Once nothing is held and two comparisons agree, this start ends without closing anything (`rewarming`,
exit status 3) and the control starts the run again, whose warm-up reads Binance's complete bars; it gets one retry, and a
second failed warm-up ends the run ([decision](../docs/plans/live-bars-missing-rewarm-20261113.zh.md)). Flat with only
reduce-only orders left at Binance, the run waits with entries closed and cancels nothing; after ten minutes the user is told
(`orphan_orders`). A bar pushed again is journalled as `bar_repeated` and never reaches the source; a longer kline received
more than 60 seconds after its close is a `late_aggregate` row.

**After a start** nothing is entered until every contract that Binance lists as trading has delivered its first mark price and its
first minute: Nautilus asks for a stream once, so one whose connection failed never comes. An entry decided on a bar waits in the queue
meanwhile, without the 60 seconds' limit above (`entry_held`, reason `first_data`); one decided on no bar, as in `on_start`, is denied natively (`entry_before_first_data`). A first minute read from Binance's REST (above) shows no stream unless its push follows, so the next one is waited for, 90 seconds from its close. Data still missing 90 seconds after the sources started is a missing bar; `entries_closed` and the notice
name one such contract, and the run starts again. As after any missing bar, an entry that a flat run's source decides on no bar before that is refused and ends the run (#7169).

**A contract not trading** (`contract_status`) closes entries on that contract alone: they are denied natively, positions and
their exchange stops stay, and the others trade on. Its status is read every minute, and entries reopen as after a reconnect.
The Live page names it beside the run's own entries. A start again to warm up waits for it, unless Binance has delisted it for
good: then the start leaves it out, and when no contract is left the run does not start again to warm up.

**A contract whose tick Binance made finer** since this start loaded it, or whose minimum notional it lowered, takes no more
entries until the run's next start, which loads the new terms: each is denied natively (`entry_denied`, `entry_terms_changed`),
the Live page names it (`TERMS_CHANGED`), you are told once with both values, and its positions, their stops and the other contracts go on. Any other change of its
tick, step or minimum notional ends the run at its next entry (`TERMS_CHANGED`): Binance may refuse a stop or close, or fill an
order in sizes the run cannot book. A start again on a flat account trades on the new terms, whatever changed; only the first
start holds the run to the market's. `live compare` replays on the market's: a difference on that contract then has the cause
`contract_terms`.

**A contract whose delisting Binance has scheduled** leaves the pool at the first read that shows it (`delisting_scheduled`): new
entries and those waiting to be sent are denied natively, exits go on. The source cancels its own resting entries.

A connection older than 23 hours is renewed natively (`reconnect_socket`) before Binance cuts it: any while nothing is open; while the
run holds, its market data alone, one at a time, in minutes 10 to 49 of the hour and seconds 20 to 25, with no entry open and no order on its way. Entries
are closed for about 40 seconds after each, and a pool of 513 contracts has about 8; so a source that decides at other minutes than around the hour can lose one then. `live compare` attributes
what the gate delayed, withdrew or denied to the cause `entry_gate`
([entry hold](../docs/plans/live-entry-hold-20261113.zh.md)). A socket down for a minute, a check not passed in ten, ten minutes of comparisons without a usable read
(`account_unread`, then `account_read`), entries
closed for the run, for a missing bar or for a contract, and the reopening are Telegram notices. No custom reconciliation
engine or second trading client is used.

## Positions Binance closed

A stop that triggered while no process heard it, a liquidation, an ADL or a close by hand leaves a position in the native cache
that Binance no longer holds, and native reconciliation does not match it.

- While Binance still holds something, only the entry rule above applies: no new entry is sent, and the run ends on the STOP
  path at a refused entry or an uncovered position.
- When Binance holds nothing at all (no position on any symbol, no open or conditional order) there is nothing to close: the
  run records `venue_closed` for each such position, then `venue_flat`, sends nothing and ends, and the control releases the
  slot. The next run starts from a fresh native identity. This is judged when a start again on a flat account has connected, at
  an entry's second disagreeing read, and when two comparisons at least 30 seconds apart both find it with
  no failed one between them, or ten do while some fail.

**A delisted contract's settlement** is not such an ending (`engine/live_settlement.py`, #6394). From five seconds before the
delisting time entries on it stay closed and, while a position is held there, the account is read every ten seconds. It is a
settlement only when the contract is `SETTLING` and orders Binance names one (`settlement_autoclose-`, `delivery_autoclose-`)
closed its positions whole; the run journals it with Binance's orders and trades (`contract_settled`) and Telegram names it.

- Closed by one order of one trade, the position is booked by native reconciliation within about 35 seconds, and the other
  contracts go on; `live compare` gives the difference the cause `settlement`.
- Nautilus 2.0.0rc7 cannot book one of several trades (likely for a position above about 800 USDT), one made while the run was
  down, or one not booked within 60 seconds of `contract_settled`: rc7 never books a trade its position check met before that,
  which can happen when the user stream lost Binance's report or the account could not be read (#6558). No other position is closed because of it: once every other position has
  its stop, the start ends as an interruption and the next one **holds** around them ([Restarts](#restarts)): no source, no
  entries, the strategy's own exits no longer managed. Once flat the run ends `venue_flat` instead of trading again. A hold can
  last long; closing the positions at Binance ends it sooner. STOP, or the run's duration passing, ends it too but closes
  nothing.
- A liquidation, an ADL or a close by hand, a settlement's name on a contract that is not `SETTLING`, an entry rejected because
  the contract stopped trading, and a settlement not proven within 90 seconds of its stop's cancel, or within 60 of the last
  mark price, are none and end the run as before.

No settlement has been observed on a real account: whether Binance cancels the contract's stops, and in how many trades it
closes a position, are not known.

## Stops, the brake and the end of a run

**Stop coverage.** Every second each open position needs stop coverage (`engine.protection`, the audit's rule), read from the
native cache. A gap that outlasts 90 seconds from when it opened (or from the last fill of a triggered stop that is closing
the whole position), or a check that cannot run, marks the run failed and takes the STOP path. A STOP_MARKET left larger than
its leg still covers it: Binance closes what the leg holds. While the run holds another position on that side, the stop
would fill the rest out of that one: after 90 seconds the run journals `stops_exceed_position` once and Telegram names the contract; the
run goes on. It does not look at a position Binance closed without the run hearing its fill, nor in a start that only holds
positions. A stop that ended while the user stream was down still counts
until two comparisons in a row miss it at Binance: that opens the gap if Binance holds more there
than the run's other stops cover, and the run asks Binance for the order. The answer also books what the stop
filled (without its commission, which that answer does not carry). A stop whose submission Binance answered with a 429 or
5xx is not sent again. Once two complete comparisons in a row, begun after it was sent and at least 9 seconds apart, do not
list it while Binance holds the position in full and no other stop covers it, the run takes the STOP path at once instead of
after 90 seconds (`protection_missing`); such a run can end `unresolved` on a flat account. While another stop or a market close
of the position is on its way, comparisons fail, a socket is down or a missing bar keeps entries closed, the 90 seconds decide.

**Drawdown brake** (`engine/live_brake.py`, design §3.5). Every 15 seconds, and 5 after a failed read (in its turn after a 403, a 418, a 429 or a `Retry-After`), the runner reads the account; equity is the USDT
wallet plus its unrealized result, so fees and funding count. Once it is 15% (or the tighter share the run was prepared with)
below the run's highest equity, which a start again carries on, the run takes the STOP path (`drawdown`), is not a failure, and
never trades again. With a position open, no equity read for 60 seconds (`drawdown_unverified`) or no mark price of its
contract for 60 seconds (`mark_missing`) stops the run, failed. The brake does not bound a gap or a rejected close. **Do not
transfer or trade by hand during a run.**

**The STOP path** disables opening decisions, cancels owned opening orders (again every 5 seconds while one stays open), waits
at most 5 seconds for their final states (`STOP_SETTLE_SECONDS`) and closes owned positions through Nautilus, keeping
protective orders until flat.

- Before its first close it reads Binance once and closes only what Binance still holds (`venue_closed` for the
  rest; a position with a close already in flight is left to that close); a whole account found flat ends the run
  `venue_flat`. If that read fails, or after 10 seconds without its answer, closes go from the cache; an answer that comes
  later still counts.
- It submits at most five closes a second (`engine.config.MAX_ORDER_SUBMIT_RATE`) and waits up to 30 seconds after the last position's first one. A close that rate denies was never sent and
  is submitted again; one Binance certainly did not take, or ended as `EXPIRED` with some of it unfilled, is sent again for what is left at most three times (`close_resent`). A close that ends so
  more often, or one whose outcome could not be learned (`INFLIGHT_TIMEOUT`: Binance may have filled it), is not retried: the
  node stops **with the position open and possibly no stop on the venue**, and `status` says `unresolved`
  ([Unresolved Live runs](#unresolved-live-runs)).
- **An entry whose outcome stays unknown** (its submission or its cancel got no usable answer) holds back no close. The stop
  goes on asking Binance for it for up to 30 seconds after the last position's first close. What it turns out to have
  filled is closed too, once and with 30 seconds of its own, and the run can end `clean_stop`. If nothing settles it, the run ends `unresolved`
  (`entry_unsettled`): its last event and `live logs` give the entry's `client_order_ids` and, from one last account read,
  the `positions` short of stops and the `entries` still working at Binance. A fill after that read has no stop and nothing
  hears of it: check that contract at Binance.
  An entry Binance had accepted whose cancel is refused throughout is the exception: Nautilus books it canceled after 30
  seconds, and the run ends on the final account read (`LIVE_ACCOUNT_NOT_FLAT`) without naming it.
- **An order proven not to be at Binance** in the same way, a stop too, does not leave the outcome unknown. With every position closed and
  none left in Binance's account the stop waits for that proof until 100 seconds after the order was sent. A run that failed for the
  silence of such orders alone (`protection_missing`, `submission_unresolved`) then ends `clean_stop` with `source_failed` and exit status 0: the
  account is free without a `reconcile`.
- A clean stop requires the completed native state and a fresh exchange observation to agree. Unknown outcomes retain the
  account slot and private originals.

**An order whose submission stays unanswered**, its cancel asked for since or not, is asked for every 10 seconds from 10 seconds on
(at once, when a start inherits it), with entries closed until it is settled and two comparisons agree. After 120 seconds the run fails through the STOP path
(`submission_unresolved`), which closes the positions it knows ("The STOP path"), unless it is an **entry proven not to be at
Binance**: that one is lost alone (`entry_denied`, `entry_never_arrived`) and the run goes on, its later starts too. The proof is two
rounds of reads begun at least 60 seconds apart, each over within 10 seconds, the first 30 seconds after the submission: Binance does not know the order's client ID, the
contract's orders since then do not hold it, no open order is it, and the contract's position is the run's. A failed or partial read does not
count; one that shows something else begins the proof anew. Nautilus keeps the order `SUBMITTED`, so one that fills after all
is booked, its source sends its stop, and entries close until two comparisons agree; until then it counts towards the 3 times equity: a later entry past that only with it is denied alone (`entry_over_with_lost`).
A stop that closes the run, and the start that finishes one, prove it once more first. A held start asks for those it inherited,
without the 120-second bound.

**A native rejection or denial fails the run** through the STOP path (`native_order_failure`), but for the entries the gate
itself denies, an entry refused for its margin or the price ([Entries denied alone](#entries-denied-alone)) and a source's own close with nothing left to close (`engine/live_refused.py`): its stop or target filled while
a reduce-only market or limit order that names the position was on its way, and Binance refuses that order (-2022) or Nautilus denies it
(`REDUCE_ONLY_WOULD_INCREASE_POSITION`). The run journals `close_refused`, sends no entry (one that
expires too soon for the wait is denied alone) and reads the account as
soon as its sockets are up and no other comparison runs. It goes on (`close_unneeded`) once a read begun after the refusal shows
nothing on that contract and side and the native cache holds the position closed. If Binance still holds some there, whoever's it
is, if both are not found flat within 15 seconds (counted again once a late Redis answers), or if the run is stopped, interrupted or killed before that, it fails as for any
other refusal. In a run already being stopped (#7042), where the stop's close and the source's meet, such a refusal is journalled (`close_refused`) and fails
nothing: the last account read decides how the run ended. It still fails the start that finishes the stop of a killed one. The -2022 is the loopback venue's answer; Binance's own has not been
read, and under any other code the run fails.

**Exchanging a position's stop** (#6915). An entry that fills in several parts within one round trip makes its source
cancel the first part's stop and send a larger one while Binance has answered neither. Two things then differ from a replay,
where both are answered at once. Neither changes an order's side, size, trigger or price:

- A cancel of a stop Binance has not answered yet, in whichever form the source sends it, waits until it has
  (`stop_cancel_held`): one that arrives first is refused. A market exit does not wait, and a
  stopping or interrupted run drops the cancel: the stop stays until the run is flat or its next start finds it,
  and a larger one sent beside it then is a breach of the order rules.
- A stop sent while the one it replaces is still being canceled is denied alone and the run goes on (or stops as asked), by the owner's decision of
  2027-01-01. It holds only where the position's stops, without those whose cancel Binance has not answered or still waits,
  leave room for the new one; any other breach of the order rules ends the run. The run journals `stop_denied` and you get a notice; the
  source receives the `OrderDenied`.

Live sends no stop of its own, and a source that acts on that `OrderDenied` does what no replay of it did: one that closes
the position then, closes it; one that sends a stop again from within the callback ends the run (`ORDER_RULE`). One that sends
the new stop on the old one's `OrderCanceled` never meets it. Any other sends the whole stop itself once the cancel is answered. If it does not, or the cancel is
refused or never answered, the position is short of its stop and the run ends after about 90 seconds (`protection_missing`),
closing its positions.

**Other failures.** Any other failure of the Observer cancels each working entry once and ends the run unresolved, closing
nothing. A source that leaves the running state by itself (`stop`, `fault`, `degrade`) enters the STOP path, marked failed.
While a run trades the control reads its key's permissions every hour: a failure is journalled once (`key_check_failed`) and
told by Telegram; the run goes on.

### Why a run stops

`stopping` names the reason. A failed run ends with a failure whatever the stop then achieves. A journal that cannot be written
stops and fails the run too, without such a row.

| Reason | Failed | When |
|---|---|---|
| `requested` | no | the operator's STOP |
| `duration` | no | the run's prepared duration is over |
| `drawdown` | no | the drawdown brake |
| `source_shutdown` | no | the source asked for the shutdown |
| `venue_flat` | no | Binance holds none of the run's positions any more |
| `held_flat` | no | a held start found the account flat; the run starts again and trades |
| `interrupted` | no | a release, a host restart, `docker stop`, a long Binance ban while the run holds nothing, a settlement it cannot book, or a start again that could not verify the account; the run starts again |
| `rewarming` | no | the run starts again to warm up on complete bars |
| `source_failure` | yes | the source raised |
| `source_not_running` | yes | the source stopped, faulted or degraded by itself |
| `warmup_failed` | yes | the warm-up failed and is not tried again |
| `entry_admission_failed` | yes | an entry was refused, not denied alone |
| `native_order_failure` | yes | Binance rejected or Nautilus denied an order, but not an entry denied alone |
| `native_event_encoding` | yes | a native event could not be journaled |
| `submission_unresolved` | yes | an order stayed unanswered for 120 seconds, and is no entry proven not to be at Binance |
| `protection_missing` | yes | a position was without stop coverage for 90 seconds |
| `protection_unverified` | yes | the stop coverage could not be checked |
| `exposure_unverified` | yes | the open positions could not be read |
| `mark_missing` | yes | no mark price of a held contract for 60 seconds |
| `drawdown_unverified` | yes | no equity read for 60 seconds with a position open |
| `persistence_failure` | yes | Redis exited, refused a write or did not answer for 30 seconds |
| `venue_disconnected` | yes | the connection was lost before the start was verified; closes nothing |
| `connected_account_unverified` | yes | the account could not be verified at the start; closes nothing |
| `observer_failure` | yes | the runner's own check failed, or it could not take up a lost or restored connection; closes nothing |

## Restarts

A run has an optional duration (none: it runs until stopped), counted from its first arming. A host restart, a release or
`docker stop` interrupts it instead of stopping it (design §3.4): working entries get their cancels, positions and their
exchange stops stay, and the runner records `interrupted` and exits 3. An entry the source sends meanwhile, in answer to such a
cancel or to a fill, is denied natively (`entry_denied`, `entry_while_interrupted`) and is no failure of the source; an order that
breaks a rule, one sent from within that denial, or any other failure of the source still ends the run; a finding the source only reports does not (below). An order whose submission Binance has not answered by then
does not fail that start: the interruption waits 30 seconds for the cancel of an entry, and the start again first learns what became of it. Only a
Binance ban that also refuses the deletion of the listen key still ends the run `unresolved` then.

| How the latest start ended | What follows |
|---|---|
| no ending event and no `STOP` file, a killed runner included | the control starts it again as itself, with the same credential and native cache: at most three starts again within any hour; past that `restart_limited` once, and the control starts it again when the oldest of the three is an hour old, unless the user starts or stops it sooner. The notice and `live status` (`memory_killed`) say when Docker reports that the runner was killed at its memory limit |
| its own refusal or failure (exit status 1 or 2) | once armed, the run is over and `unresolved`; before arming it is `not_armed`: prepare a new run. Never started again |
| a STOP or lapsed duration before the connected start was verified | no source is built if none was yet; it ends through the STOP path, `clean_stop` when the account is flat, else `unresolved` |
| a start, the first too, in which Nautilus could not connect, and a start again whose account read failed (`LIVE_ACCOUNT_UNAVAILABLE`), whose clock is outside the limits (`LIVE_CLOCK`), whose socket dropped before it was verified, or in which Nautilus could not read the account's state | given back (exit 3) and started again within the hourly limit. **While the clock stays outside the limits nothing checks the run's positions and stops.** A first start refused at its first read never armed (`not_armed`); one whose connected read fails, whose socket drops or in which Nautilus, once connected, could not read the account's state ends `unresolved`. Connecting includes the listen key and a first read of the account, and Nautilus reports one timeout for all of it, so the cause may be the account as well as the network: the notice names both, and a fault of the account uses up the hour's three starts, after which the control waits as above |
| a Binance ban refuses the run's requests | a run that holds nothing, with no order open or unanswered, ends at a ban of more than five seconds as an interruption (exit 3), also when the ban refuses the deletion of Nautilus's listen key; the next start waits for the ban's end. So does a refused deletion under a ban at the end of a flat start that warms up again, of a hold that found the account flat (`rewarming`, `held_flat`, exit 3), and, for an IP ban (HTTP 418) alone, of a hold given back or interrupted with no entry order left: its positions and stops stay as its latest account read showed them, and the next start holds around them again after the ban. Any other error on the way out ends it `unresolved`, and so does that refusal without a ban or in a trading start that holds |
| killed after it journalled a stop that ends the run, or a `close_refused` without its `close_unneeded` | started again only to finish that stop: no source, no entries, through the STOP path to `clean_stop`, `venue_flat` or `unresolved` (`engine/live_stop.py`) |
| an interruption (a release, a host restart, `docker stop`) or a new warm-up, in a start whose source had reported a finding of its own (`replay_integrity_findings`, not caused by the entry gate) | started again like any other: the finding is journalled (`source_findings`) and the notice names it; the source built anew does not know it. When a stop, the duration or a failure ends the run, a journalled finding of any of its starts marks it failed: exit status 1, and the account stays taken until you reconcile, also when it is flat. A start killed before its end is over may journal none. A native rejection or denial that ends a run still does, also at an interruption |
| any other start of an armed run | refused `LIVE_COLD_RESTART` |

A start again reads the account first and checks the clock. On a flat account it then reads every contract's commission, which
takes minutes with 68 contracts or more, and the account once more. It checks the account modes (`resuming`), builds the source,
warms up and trades. One that holds or finishes a stop reads no commission.
With anything open it **holds** (`resuming` with `held`): no source, no entries, the account read every 30 seconds (sooner while a settlement is awaited) until it is
flat (its stops, or a close at Binance); then that start ends (`venue_flat_while_held`, exit 3) and the next one trades. STOP
during a hold ends it as `reconcile` does.

A start again also holds on a flat account while the journal leaves an order submitted and nothing heard of it (an interruption or a
kill came before Binance's answer). It cancels that order if it is an entry, and asks for it by its client order ID, never sending it again. The start
ends (`held_flat`) once the order has its end and the account is flat, or once ten reads (about five minutes) found nothing at Binance,
and the next one trades. If Binance never knew the order, that one opens nothing until an entry is proven absent and lost alone, after 120 seconds; a stop or close, or an entry without that proof, ends the run then (`submission_unresolved`), as
does one Binance rejected; a STOP before the outcome is known ends it `unresolved`.

A held start checks what protects the positions it inherited (`engine/live_held.py`): on each side of each contract the stops
at Binance that close it must hold at least the position's quantity. It journals `held_covered`, or `held_uncovered` with the
`positions` short of stops and the `entries` still working, and withdraws the entry orders it inherited, again every 5 seconds
while one stays open (`entry_cancel_requested`). **The check tells; it does not act**: a held start places no stop and closes
nothing, and the drawdown brake does not run while it holds. Three reads in a row that fail or come without the account
are told as an answer that could not be read (`unreadable`, with the `code`), at most once an hour unless twenty in a row fail; the next one that shows something open says again what it found. A native rejection or denial of an inherited order fails the run.
The Live page and Telegram tell each of these steps, a position with no stop in its own words.

## Reconciliation and custody

`reconcile` reopens the same native cache and queries the venue without constructing the trading source; it issues no trading
command. It first reads the whole account, and again when it ends: with no position on any symbol and no open or conditional
order it records `venue_flat` and releases the slot without a native match. The run's native records may then lack the close,
and the account snapshot in its directory is the record. It accepts the retained account modes without requiring positive funds.

- A run whose runners are all proven exited without `armed.json` or a `connecting` event placed no order: the control releases
  the slot (`not_armed`), and its run ID cannot start again. A runner still alive, a missing container or an unknown launch
  keeps the slot.
- A manifest's format (`live-run-6`) binds the checks to the runner. A run an earlier version prepared stays on disk under
  `runs/`, and nothing reads it; only its runner container, while still running, keeps the account (`live/inventory.py`). A run
  without a credential version blocks credential changes (`LIVE_CREDENTIAL_BUSY`).
- An ended run (`clean_stopped`, `reconciled_flat`, `venue_flat`, `not_armed`, or a finished preflight) gives up its containers
  and network; their logs go to `containers/` in the run directory. An unresolved run, or any runner that has not exited, keeps
  everything `reconcile` needs. After a removal `reconcile` is refused; a run that only preflighted may still `start`.

## Demo

A run trades either the real Binance account (`live`) or [Binance Demo Trading](https://www.binance.com/en/demo-trading)
(`demo`): its own account, API keys, order book, prices and funding, on `demo-fapi.binance.com` and
`demo-fstream.binance.com`. The Live page's Live/Demo switch picks the environment, which the run's manifest keeps
(`config.environment`). Each environment keeps its own saved key versions under `credentials/<environment>/`, and a run binds
a version of its own environment only (`LIVE_CREDENTIAL_CHANGED` for the other's). The venue refuses the other environment's
key as well: a demo key in a live run at the key check (`LIVE_KEY_UNVERIFIED`), a live key in a demo run at its first signed
read (`LIVE_ACCOUNT_UNAVAILABLE`). Demo keys come from Binance Demo Trading's API Management.

A demo run goes through the same preparation, admission and runner as a live one. Only these differ:

- Its trading, account reads, klines, funding and kline side connection use the demo hosts; its metrics, premium index and
  index price come from production (`fapi.binance.com`), which demo does not serve alike. Its egress admits those three hosts
  alone, a live run's egress production's two.
- The key permission check is skipped: demo serves no `apiRestrictions`, and its keys reach no real funds.
- `TERMS_CHANGED` compares demo's instrument terms with the market's, so a contract whose demo step differs is refused
  (BTCUSDT on 2026-11-21; ETHUSDT and SOLUSDT matched).
- It is labelled Demo on the Live page, in Telegram and in the daily summary. `live compare` and the daily comparison run as for
  a live run, but demo's prices and funding are not the archive's: the comparison says so (`note`) and is never evidence that
  Live and the replay agree.

### Demo on a workstation

An Agent runs demo trials with no step from the user on the workstation's own Demo-only control
([design](../docs/plans/live-demo-local-control-20261129.zh.md)): the same `live serve` on the service image the workstation's
compose runs, with its own private root under `$TRADE_DATA/live-demo`, never the release host's, so a demo run never takes the
real account's slot. Its authority is its own snapshot (`live-demo-v1`): it saves, removes and binds only `demo` keys and
prepares and launches only `demo` runs (`LIVE_DEMO_ONLY`).

```sh
python3 -m deploy.live_demo up                       # start or keep the control; save the .env Demo key
python3 -m deploy.live_demo request GET /api/live    # the Live page's API; a POST body on stdin
python3 -m deploy.live_demo down                     # stop and remove the control; its root and runs stay
```

`up` reads only `BINANCE_DEMO_API_KEY` and `BINANCE_DEMO_API_SECRET` from the main checkout's `.env` (no other line, a
production key's included) and hands them on stdin to the control's `credential_save` of `demo`; a selected Demo version
already holding them is kept, and one a run still holds stays selected. It prints the selected version's `credential_ref`,
which a preparation names. The value never reaches argv, the Docker environment, a log or the output. The release host's
control never reads `.env`. Then an Agent prepares (`POST /api/live/runs`), preflights and starts
(`POST /api/live/runs/<run>/<action>`) as the page does, with the same checks (Paper reconciliation on this workstation's Paper
runs).

Use demo to rehearse the start path, orders, stops, restarts and reconciliation before the real account
([trial checklist](../docs/plans/live-real-account-trial-0.5.zh.md)); fees and funding actually charged, the available-balance
basis, liquidation and real depth still need the real account.

## Evidence pack

Each Live run keeps what a replay of its source needs for comparison in `evidence/` of its private output
(`engine/live_evidence.py`), never the ledger.

`market.jsonl` holds the market rows Paper journals too (`engine.realtime.MarketRows`):

| Row | Holds |
|---|---|
| `bar` | every one-minute bar the source received (longer klines are Binance's, which a replay's export holds) |
| `warmup` | per contract and period (`FUNDING` for settlements) the digest of the history delivered: `bars`, `first_ts_event`, `last_ts_event`, `sha256` |
| `kline_events`, `kline_socket` | Binance's time for each closed kline (`ts_event` and a `[symbol, ms after the close]` pair per contract), and its side connection's state |
| `metrics` | `ts_event` and the four values, a missing ratio null; it reached the source 10 minutes later (20 where it declares `METRICS = "1-HOUR"`) |
| `premium_index`, `index_price` | `ts_event` and `close`, 5 minutes before it reached the source |
| `metrics_unsubscribed`, `premium_index_unsubscribed`, `index_price_unsubscribed` | the `instrument_id` no longer followed |

What arrives after a stop request reaches neither the source nor the file. Quotes, trades, MARKs and funding rates are not
kept: `live compare` settles funding at Binance's published rates.

`reports-<ns>/`, written when the node stops in `run` and `reconcile`, holds `orders.csv`, `fills.csv`, `positions.csv`,
`account.csv` and `order_events.jsonl.gz` from the native cache, through the writers a replay uses. They cover the whole run,
except `account.csv`: Nautilus purges account states older than a day, so for a node that ran over an hour it holds the last
day.

The account, its settings, the wallet and Binance's instrument terms at start are the `preflight-*.json` and
`connected-account-*.json` observations beside it, with each contract's commission if that start could trade. Recording never changes the run: a failed write journals
`evidence_unavailable` once per part and the run goes on.

## Unresolved Live runs

`status` says `unresolved` when a run ended without proof that the account is flat: a failed check, a rejected or failed close,
a runner that failed or refused (exit status 1 or 2, with or without an `unresolved` event), or a `reconcile` stopped before
flat. A killed or interrupted runner is not unresolved: the control starts it again ([Restarts](#restarts)), unless `STOP` was
asked for and the runner had journalled no begun stop to finish. **A position may remain at Binance, with or without its stop,
and nothing will close it.** When Telegram notifications are set up, the control sends a message within about ten seconds of
seeing the run unresolved, but with no delivery guarantee: someone must still watch `status` for the whole of a real run and
act at once. `stop_reason` and `live logs` say what happened.

Five states leave a run without its strategy or its control though it is not `unresolved`; each is told once by Telegram
(`live/notify.py` `watch`). Check the position and its stop at Binance first.

| State | Told after | What to do |
|---|---|---|
| its records cannot be read (a damaged line) | a minute | keep them as they are |
| a declared input (`inputs/strategy.py` or `universe.json`) is missing, unreadable or changed | a minute | put the original file back. The control neither starts it again nor reconciles it; it can be stopped, and once it has ended flat its slot is released |
| Docker does not show its container | ten minutes | find why on the host |
| it was interrupted and the control's start is refused every pass | ten minutes | act on the refusal named, such as `LIVE_KEY_UNVERIFIED` after the host's address changed |
| it is up and trading but has written no minute result | ten minutes | read `live logs` |

To settle an unresolved run:

1. If `status` says `running`, stop it (Stop on the Live page, or `live stop`) and wait until it no longer does.
2. At Binance, on the same account, close the position and cancel every open and conditional order, including the
   run's stops. Release needs the whole account flat: any other position or order keeps the slot.
3. Reconcile the account on the Live page (Reconcile account…). On a flat account it ends at once and `status` says
   `venue_flat`, with the slot released. If it finds anything open it observes without trading until the run's
   duration or a `live stop` (after any `live stop` of this run, at once), checks the account again and ends
   `unresolved`: act at Binance and reconcile again.

A run that did not end cleanly (exit code 1) but whose latest ending event is a flat one takes step 3 alone; `status` and
Telegram say so instead of warning of exposure.

A run whose own journal (`out/events.jsonl`) ends in a line cut short, by a full disk or a power loss, is `unresolved` too and
takes the same steps: the cut line may have been its end, so it never starts again. The reconciliation first moves that line to
`out/events.jsonl.cut-<observed_ns of the start that left it>`, kept as evidence. A damaged line anywhere else, or in the
control's own journals, is still refused (`LIVE_JOURNAL_UNAVAILABLE`), but while the runner is up `status` says `running`.

Use one fixed private root for the configured account. The local lock cannot exclude manual trading or another host. Keep its
inputs, native cache, logs and lifecycle originals together; a dead container is not evidence of a flat account. See
[the implementation and storage decision](../docs/plans/binance-live.zh.md).
