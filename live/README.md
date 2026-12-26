# Live execution

`python -m engine.live` is a separate, credential-bearing Binance USD-M entry point. It does not use
the Paper Sandbox account, delayed callbacks, fee model, funding adjustments or checkpoint protocol.
A run is prepared, started and reconciled only from the Live page, through the paired control
([Live on this host](../deploy/remote/README.md#live-on-this-host)), with a credential saved there, or, for
Binance Demo Trading only, through a workstation's Demo-only control ([Demo on a workstation](#demo-on-a-workstation)). It uses a private
execution directory and never writes an execution into the research ledger or Paper database. Every effect requires
the release's own control snapshot and current release authority. All installed keys share one durable run/reconcile
slot.
Missing installation metadata does not enable standalone execution. `python -m cli.main live status|logs|stop` takes
the canonical `--root` and a run ID: `status` and `logs` only observe, `stop` only requests STOP; the paired
controller performs host cleanup. Native account/order/position ownership is unchanged.

Design rationale, history and dated decisions once written here: [`docs/plans/live-readme-rationale-20261214.zh.md`](../docs/plans/live-readme-rationale-20261214.zh.md).

As for Paper, the Live page chooses the run: the candidate is the version selected in the research graph (on the release host, which draws none, in the toolbar's Version), and the
contracts (default: its last research replay's) and leverage are typed there. Preparation reads the candidate at the
research ledger's head, which becomes the run's `research_at` (kept in its manifest); a candidate absent there or whose
source does not load is refused (`LIVE_SOURCE_MISSING`). The contracts' membership comes from the market directory
(`LIVE_UNIVERSE` when it cannot) and is frozen in the run's inputs. Preparation writes everything under
`staging/<run_id>` and renames it into `runs/` whole, so a run is either prepared completely or not at all.

Every page action carries a request ID, and the effect's own rows carry it: the `prepared` and `launch_requested`
lifecycle rows, and a saved credential's version reference, which is derived from it. When the page gets no reply, it
shows the run's or key's state as Live reads it and offers **Send again**, which sends the same request: a published
preparation is returned as it is (never read again at a new head), a launch whose `launch_requested` row exists is not
made again and reads no key, and a save cut short finishes. The same ID naming another operation is refused
(`LIVE_REQUEST_CONFLICT`). `launch_requested` is fsynced before `docker run` under a deterministic container name;
while that container cannot be found and nothing recycled the run since, no new launch of it is made, the control's
own restart included (`LIVE_DOCKER_UNAVAILABLE`), and STOP stays available. `preflight` captures immutable source
inputs from the research reader at that commit, pins a main-CI runtime digest, queries the account and applies the
account and source checks `start` will repeat, so `status` says `preflight_failed` and `logs` gives the refusal before
any account slot is taken. Live runs only the candidate's own source, read from the ledger at that commit; there is no
adapted file, and a source hash that is no longer the prepared one is refused (`LIVE_IDENTITY_CHANGED`). The result
shows the candidate at that commit. Preparation first needs the candidate's closing history test, read at research_at,
to have decided that it passes the closing rule (`report.history.require_unfalsified`): it refuses
`LIVE_CANDIDATE_FALSIFIED` for a candidate the test judged failing and `LIVE_HISTORY_UNDECIDED` for one it has
not decided (no history test, a verdict missing a reading, or a line opened before the rule, whose verdicts are a
display-only re-read). It also records the replay evidence at research_at: a
passed sealed run, or a completed `replay explore` whose audit passed and whose trading window lies inside a research
trial's window of the same source, whatever that trial's execution environment, of that exact source on exactly the
run's symbols in `bars` at the run's leverage (the replay's effective configuration), on a replay image whose
`--describe` reports the execution image's `source_files_sha256`, `audit_source_sha256` and `dependency_lock_sha256`
(the same replay code). A sealed run on other replay code counts through an explore that reproduces it on matching
code (`replay reproduce`). The manifest lists each (`evidence`) and the review shows them. A run that records none may
still check the account, so the wallet a replay must start near is read before there is one: its `preflight` keeps the
account observation, makes every other check and then refuses `LIVE_EVIDENCE_MISSING`; its start (`run`) is refused
`LIVE_EVIDENCE_MISSING` by the control before any key or container, and by the runner too, so a run is prepared again
once a replay exists (`docs/plans/live-wallet-read-first-20261121.zh.md`). In `preflight` and `run` the runner then
needs one that started within 10% of the USDT wallet it observes, or refuses `LIVE_EVIDENCE_BALANCE`. To back a run,
the launch page's Replay at wallet asks the serving control to replay the newest passed sealed run of the source on
exactly the run's symbols in `bars` at the run's leverage by its own recorded identity, changing only the starting
balance (the wallet the account check read, to the cent below) and the image (the execution image), in a child
container of its own image (`live wallet-replay`, `live/wallet_replay.py`; one at a time). Nothing is stored: the
control holds each attempt and its audit's outcome in memory and the page shows them; preparation asks the control and
records a passed one as an `evidence` entry naming that sealed run, at the wallet's balance, on the execution image,
after checking the sealed run would back the run itself. Last, `start` needs a reconciled Paper run of the source
(`live/reconcile.py`; preparation and the account check do not, so the wallet is read while Paper runs): a sealed run
whose status is `complete`, of the same `source_sha256` on the same contract set, whose image reports Live's replay
code, not held after an interruption, whose `paper compare` on the archive (never the preliminary REST minutes) has at
least one order group that agrees with its replay, no group of cause `unexplained`, no look-ahead suspect and no
unexplained equity minute, and whose compared window crosses two UTC day boundaries, each with ten minutes after it
(Gate A, `docs/plans/paper-parity-gates-20261207.zh.md`). Leverage need not match. A run's first start runs in `live
web-command` and, before any key or container, asks the serving control over its socket (`GET
/api/live/candidates/<strategy>/<revision>/paper/<SYMBOLS>`); until the answer is reconciled it refuses
`LIVE_PAPER_UNRECONCILED` with the reason: no matching run, the comparison not done yet (the first ask starts it; a
run the market does not cover yet is compared again an hour later), or the check that failed. `start` takes the
prepared run ID, the same saved credential version and the run's `source_sha256` as the confirmation, then repeats
account admission. A run trades each of its contracts with its own instance of the source, as a replay does: each
instance has its own strategy ID (`LIVE-<run>-<coin>`) and orders only on its own contract (`ORDER_RULE`, as in replay
and Paper), and instances coordinate legs through state the source shares between them
(`docs/plans/cross-line-fusion-20261111.zh.md` §5–§7). Admission requires a flat account, Hedge/Multi-assets mode, and
on every contract CROSS margin, the declared leverage, no automatic margin addition and Binance status `TRADING`. The
venue's leverage is observed, never changed or copied into a simulated account. A complete v2 account response must
show finite nonnegative wallets and eligible USDT wallet cash and available balance each covering the cash floor (85%
of the USDT wallet). Other collateral is not converted into an entry allowance. CROSS does not isolate this budget
from the rest of the account. Credentials are mounted only into the Live runner, not placed in argv or Docker
environment.

The execution client uses native `HEDGING` with `use_position_ids=False`; the source runs native `HEDGING`
(virtual positions, one per entry order, on the account's LONG and SHORT sides) with UUID client order IDs. Allocation, initialization and registration must
preserve each instance's assigned strategy identity and those settings. Native managed stop is disabled and
native market exit must use reduce-only orders. The strategy OMS describes local
ownership; it is separate from the account's ability to hold both LONG and SHORT legs.

Order commands remain closed until a fresh account observation after native startup passes admission. Late results
after STOP or the 30-second deadline cannot dispatch an entry.

A lost connection closes entries; it does not end the run (`engine/live_connection.py`, design
`docs/plans/live-continuous-operation-design-20261110.zh.md` §3.2). A disconnect before the connected start is
verified still ends the run, since nothing was admitted. After it, any Binance socket that goes down closes the entry
gate: working entries get one native cancel each (REST, so a lost socket does not block it; an entry can still fill if
the cancel is lost or loses the race, and its source protects it as usual). An entry the source submits, or one still
waiting for its account check, passes every other entry check and is held unsent (`entry_held`). When the gate reopens
it takes its account check as any entry and is sent once, unchanged (`entry_released`), if that happens within 60
seconds of its decision (for GTD, early enough that it leaves with more than 600 seconds before it expires, as any
entry) and before the source receives another bar of the type it decided on. Otherwise the run ends with
`LIVE_CONNECTION_UNVERIFIED` before that bar reaches the source (`entry_refused`, detail `entry_hold_expired` or
`entry_hold_bar`). An entry its own source cancels while it waits is never sent: the source gets `OrderCanceled`, and
the run goes on. An entry a source submits while its market exit runs, and that passes the entry checks, is denied
natively at once (`entry_denied`, `entry_during_market_exit`), and the run goes on. A gate closed for a reason no
check clears (below) refuses entries at once, held ones included, except a missing bar or a contract not trading.
After a missing bar alone, an entry staged when it closed, and a new one that passes every entry check while the run
holds a position, are denied natively and the run goes on (`entry_denied`). When a comparison, or an entry's own
account read, finds a contract's Binance status other than `TRADING`, entries on that contract alone close
(`contract_status`, with its `symbol`): its staged and held entries and every new one on it that passes the entry
checks are denied natively, flat or not, and the run goes on; working entries and positions with their exchange stops
stay, and the other contracts trade on. Its status is then read every minute; back at `TRADING`, the run's entries
reopen after the same two agreeing comparisons as after a reconnect. A start again to warm
up waits for a contract that is not trading, unless Binance has delisted it for good (`SETTLING`, its `deliveryDate`
past): Nautilus loads no such contract, so every trading start leaves it out (no instance, no warm-up, only its
native identity) and the others trade; `live compare` leaves it out of that start's replay. Traded again
by Binance, it gets an instance at the next trading start. When none is left, the
run does not start again to warm up. A native denial gives the source `OrderDenied`; nothing is sent. An order the
cache already holds, an entry submitted from within a denial's callbacks, or a denial that fails is refused, and the
run ends. `live compare` attributes a fill the gate delayed, withdrew or denied, or its source cancelled while the
gate held it, and a decision Live refused after a hold, to the cause `entry_gate` (decisions
`docs/plans/live-entry-hold-20261113.zh.md`, `docs/plans/live-bars-missing-rewarm-20261113.zh.md`). Reductions,
cancels and closes from the source and the Observer go on (REST); exchange stops stay at Binance. When every socket is
back, entries reopen only after two comparisons of a REST read with the native cache, at least 30 seconds apart, both
agree, contract by contract, on its instance's positions per side and open orders by venue ID, on the account modes,
nothing on a symbol outside the run, and a live bar received since the reconnect. A disagreement restarts the check.
Orders at Binance the cache does not know are canceled with every order on their contract (native cancel-all, regular
and conditional), and entries then stay closed for the run, as they do after changed account modes. An external bar
stamped no later than the last of its type (a closed kline pushed again, revised or not) is journalled as
`bar_repeated` and never reaches the source. A missing external bar on any contract is not patched: entries on every
contract close and working ones are withdrawn; a position keeps its instance and exits. While the run holds no
position, no instance of a trading contract sees a further bar, an order of the run left open included. Once no
instance holds a position, order or held entry, after two agreeing comparisons this start ends without closing
anything (`rewarming`, exit status 3). The control starts the run again, whose warm-up reads Binance's complete bars
(decision `docs/plans/live-bars-missing-rewarm-20261113.zh.md`). If that warm-up fails, the start ends the same way
once more (`rewarming` with `retry`; it counts toward the control's four run launches an hour); a second failure ends
the run. A kline longer than a minute the source receives more than 60 seconds after its close is a `late_aggregate`
row in the evidence pack, which `live compare` attributes as `late_aggregate`. Flat with only reduce-only orders left
at Binance, the run waits with entries closed and cancels nothing. Once agreeing comparisons (every five minutes) have
seen them at Binance for ten minutes, the user is told (`orphan_orders`): 10 to 20 minutes after the account went
flat. The comparison also runs every five minutes while entries are open; two disagreeing reads in a row close them.
While nothing is open, a connection older than 23 hours is renewed natively (`reconnect_socket`) between seconds 20
and 40 of a minute. With a position open, the existing 60-second rule for a missing mark price still stops the run. A
socket down for a minute, a check not passed in ten minutes, entries closed for the run, for a missing bar or for a
contract not trading, a start again to warm up (and its one retry), reduce-only orders left after a missing bar, and
the reopening after such a notice are Telegram notices. No custom reconciliation engine or second trading client is
used.

A run never ends by itself, so its native cache must not grow without bound (design §3.9, `engine/live_cache.py`). In
memory, Nautilus purges account states older than a day each hour, starting an hour after the start, so a start still
loads the whole list first.

A close Binance made that the native cache never received leaves a position in the cache that Binance no longer holds:
a stop that triggered while no process heard it (the runner down, the user stream down), a liquidation, an ADL, a
close by hand. Native reconciliation does not match it. Two rules bound what the run does on such a cache:

- An entry is not sent while Binance's positions differ from the native cache's. Each entry's own account read is
  compared, contract by contract and side by side, with its instance's positions in the cache. A fill between the read
  and the comparison disagrees for a moment, so the entry reads once more (`entry_reread`); a second disagreeing read
  refuses it (`LIVE_CONNECTION_UNVERIFIED`) and the run ends as for any refused entry, on the STOP path. The periodic
  comparison (every five minutes) finds the same difference later, as before. The same holds for an order Binance
  works on the run's contracts that the cache does not hold as working. An `entry_reread` whose `positions` is empty
  was caused by such orders; they are in its `observation`.
- When Binance holds nothing at all (no position on any symbol, no open or conditional order) and the cache still
  holds a position of the run, there is nothing to close and a close could only be rejected: the run records
  `venue_closed` (venue `0`) for each such position, then `venue_flat` with that read, sends nothing and ends (exit 0
  unless it had failed otherwise), as a reconciliation that finds the account flat does. The control releases the slot
  (`venue_flat`); the next run starts from a fresh native identity. This is judged at three points: when a start again
  on a flat account has connected and its reloaded cache still holds a position (nothing of that start is in flight);
  at an entry's second disagreeing read; and when two comparisons at least 30 seconds apart (one native position
  check) both find it.

Where Binance still holds something (a stop left behind, part of the position), only the first rule applies: no new
entry is sent. A position whose close is found by the 90-second stop-coverage rule before any comparison (a
liquidation that also removed its stop) takes the STOP path. The STOP path reads Binance before its first close (see
the stop-coverage paragraph below) and closes only what Binance still holds. The run does not go on trading by itself
after any of these endings.

One close Binance makes is not such an ending: the settlement of a delisted contract (`engine/live_settlement.py`,
#6394). From five seconds before the contract's delisting time (exchangeInfo `deliveryDate`) entries on it stay closed
(`contract_status`), and while its instance holds a position there the account is read every ten seconds. Once Binance
holds no position on it, the read also takes Binance's orders on the contract and their trades. It is a settlement only
when the contract is `SETTLING` and orders Binance names one (`settlement_autoclose-`, `delivery_autoclose-`) closed
its positions whole. The run journals it (`contract_settled`) with that account read (`settlement-account-<ns>.json`,
whose `settlements` holds Binance's orders and trades: their name, exact price and commission), and Telegram names the
contract and the cause. Where each position was closed by one order of one trade, the instance then claims the
contract's external orders natively, and native reconciliation books the trade within about 30 seconds at its fee and
its price rounded to the contract's tick; no entry is sent in between, the contract takes no more, and the others go
on. `live compare` gives the difference it makes the cause `settlement`.

Nautilus 2.0.0rc7 cannot book the other settlements, and the run closes no other contract's position because of one:

- one of several trades: rc7 books only the first trade of an order the run did not send (the trades after 32
  delistings read on 2026-12-25 were of about 800 USDT each, so a larger position is likely to be split);
- one made while the run was down, or before the adapter's hourly reload of its contracts had it booked: rc7 loads no
  contract that is not `TRADING`; and a claimed one not booked within 60 seconds.

Its position, which Binance no longer holds, needs no stop and no mark price from the read that proves the settlement. The start that
finds one ends as an interruption does, once every other position has its stop (the 90-second rule still judges them):
nothing is closed and every stop stays at Binance. The control
starts the run again, and it holds around the other positions (a held start, below): no source, no entries, their stops
at Binance read every 30 seconds, the strategy's own exits no longer managed. Once the account is flat the run ends
`venue_flat` instead of trading again. A hold can last long: until each of those positions is closed by its stop, or by
the user at Binance, which ends it sooner; then start a new run. STOP, or the run's set duration passing, ends it too
but closes nothing: the positions and their stops stay at Binance.

The rest is no settlement to the run and ends it as before: a liquidation, an ADL or a close by hand; a settlement's
name on a contract that is not `SETTLING`; an entry Binance rejects because the contract stopped trading; and a
settlement not proven within 90 seconds of its stop's cancel, or within 60 of the contract's last mark price (one of
the 32 first traded 697 seconds after its delisting time).

No settlement has been observed on a real account. The client ID's prefix is the one Nautilus expects; whether Binance
cancels the contract's stops, and in how many trades it closes a position, are not known.

Any other failure of the Observer sends the same one cancel per working entry and ends the run unresolved, closing
nothing. A source that leaves
the running state by itself (`stop`, `fault`, `degrade`) enters the normal STOP path, marked failed.

Orders follow the [shared order rules](../engine/README.md#subscriptions-orders-and-stop-coverage); Binance Futures in
the pinned release refuses linked OCO/OTO order lists, which the rules exclude everywhere. Live adds custody on top:
the account is flat when the run starts; each entry then waits, in order, for its own fresh account check (cash of at
least the budget, the 3-times exposure limit against that check's equity) before dispatch, and may join the run's open
positions and orders. The drawdown brake counts the whole run. A GTD order goes to Binance with its expiry, which
Binance [keeps to the
second](https://developers.binance.com/docs/derivatives/usds-margined-futures/trade/rest-api/New-Order) and refuses
when less than 600 seconds ahead. The order rules hold all three paths to the same two terms: a whole second
(Nautilus's client denies a fraction of one before sending) and at least 605 seconds after the strategy submits it. A
Live entry waits for its account check and is sent only with more than 600 seconds left (the client denies an expiry
not strictly more than 600 seconds past its own clock; `LIVE_ORDER_UNSUPPORTED`): the other 5 seconds are that
check's, so an entry the order rules admit is sent whenever its check takes under 5 seconds. The order can end up to a
second early, or late in extreme markets, and in the 2026-11-06 trial such an end came back `CANCELED`, not `EXPIRED`.
An expiry is no precise end time, and a stop placed GTD (a STOP_LIMIT; the order rules refuse a GTD STOP_MARKET) stops
protecting when it ends. The Observer temporarily holds only that unsubmitted native order, then checks its expiry,
current native cache, connection, STOP, persistence, native source Running state and cash budget before calling native
submit. It never retries, fabricates an order event or persists a dispatch queue. An entry refused at any of these
steps (a failed or late account read included) ends the run one way: each entry not yet sent is journaled
(`entry_refused`), the run is marked failed and takes the STOP path with `stop_reason` `entry_admission_failed`, which
withdraws working entries and closes the run's positions. A run may enter any number of times; each entry passes its
own admission. Besides the native portfolio equity of the order rules, Live also measures the 3-times limit
(`engine.order_rules.ENTRY_EQUITY_MULTIPLE`) against replay's equity, the USDT wallet plus its unrealized result, in
the account observation the entry's own admission read, which may hold the run's own positions and orders on its
contracts (no other symbol's), and checks the status, terms and minimum size of the entry's own contract. That
admission still requires a USDT wallet of at least the budget; Binance's available balance subtracts the run's own
initial margin, so it is not read against the floor once the run may hold positions. The budget is a cash floor, not a
size limit: a source sizing from equity at up to 3 times stays admitted however its equity grows. The venue leverage
is observed, never set; an entry above the cash needs it set high enough on the venue. It is not a realized execution
amount or loss guarantee, including for a SELL filled higher than its limit. Reductions also require the position to
be the instance's own, on the run's account and the instance's contract. Live does not claim hostile-code isolation
for the source.

Before a `preflight` or `start` of a live run takes the account (a demo run's key is not read: [Demo](#demo)), the
control's process reads the key's own permissions once from
`api.binance.com`, which the runner's egress deliberately cannot reach: a key that can withdraw is refused
(`LIVE_KEY_WITHDRAWAL`), an unclear answer or failed read is refused (`LIVE_KEY_UNVERIFIED`), and so is a key with
no IP restriction (`LIVE_KEY_IP_UNRESTRICTED`), for every run, timed or not. The runner then bounds its own clock against the venue's time, because native
requests may sign with it while signed reads here carry the venue's time: at most 1000 ms ahead (the venue's limit) and
2500 ms behind (half the 5000 ms `recvWindow`), or `LIVE_CLOCK`. The reading is kept in the private preflight snapshot.

How to write a candidate that runs in Live: `.agents/skills/research-round/references/live-candidate.md`.
On every one-second observation of a `run`, each open position needs stop coverage (`engine.protection`, the
audit's rule), read from the native cache because Binance Hedge orders carry no `reduceOnly` on the wire. Once a gap
outlasts 90 seconds from when it opened (or from the last fill of a triggered stop that is closing the whole position; a stop the
native cache keeps `ACCEPTED` has triggered once Binance replaced its order ID, or the last comparison found that ID
among the regular orders, not the conditional ones, which is normally within five minutes when the user stream lost the
trigger), or when the check itself cannot run, the run is
marked failed and takes the STOP path. A STOP_MARKET left larger than its leg still covers it: Binance neither resizes nor
refuses it, and at its trigger closes what the leg holds (Binance Demo, a LONG leg, #5652). A stop the native cache
holds but the venue lost is found only by native reconciliation. A failed flat run keeps the account slot until
`reconcile`. Before its first close the STOP path reads
Binance once: a position Binance holds less of (its leg closed by hand, a liquidation or ADL outside the run) is
closed only for what Binance still holds and journalled `venue_closed`; once nothing else is open and the run's orders
(the orphan stops included) are canceled, the run ends `venue_flat`. When that read finds the whole account flat, the
run's orders the cache still holds as working (a stop that filled while no event reached the cache) are not at Binance
and are not canceled: the run ends `venue_flat` on the read after the node stops. If that read fails, closes go from
the cache. The STOP path submits at most five closes on each one-second tick, and the next ones once those are done
(`engine.config.MAX_ORDER_SUBMIT_RATE`). A close that rate still denies (the instances' own orders count toward it)
was never sent: it marks the run failed like any denied order and is submitted again on a later tick. A close Binance
certainly did not take is sent again on a later tick, at most three times per position (`close_resent`); it fails the
run like any rejection. A close rejected more often, or one whose outcome rc7 could not learn (`INFLIGHT_TIMEOUT`:
Binance may have filled it), is not retried: the node stops with the position open and possibly no stop on the venue,
and `status` says `unresolved` (see [Unresolved Live runs](#unresolved-live-runs)).

The drawdown brake (`engine/live_brake.py`, design §3.5) replaces the per-run loss limit. Every 15 seconds during a
`run` the runner reads the account over REST; equity is the USDT wallet plus its unrealized result, so fees and
funding count. The run's highest equity starts at the equity it armed with and is journalled whenever it rises
(`equity_peak`), so a start again carries it on. Once equity is the brake's share below it (`drawdown_brake`, 15% or a
tighter share the run was prepared with), the run takes the STOP path with `stop_reason` `drawdown`, writes the
account read beside it, is not a failure, and never trades again. With a position open and no equity read for 60
seconds the brake cannot be applied: the run stops, failed (`drawdown_unverified`); so does a position with no mark
price of its contract for 60 seconds (`mark_missing`). The cash floor is 85% of the USDT wallet at the first arming:
the start needs that much USDT wallet and available cash, each later entry that much USDT wallet. The brake does not
bound a gap or a rejected close; a trigger makes one close attempt. Do not transfer or trade by hand during a run.

Each entry's account read and the connection's comparisons also bound the clock (`LIVE_CLOCK`): an entry that passes
every other entry check but the clock is denied natively through the gate (`entry_denied`, `entry_clock_skew`) and the
run goes on, the next entry taking its own read; a read with no usable server time, or no gate to deny with, still
refuses it and ends the run, and so does an entry submitted from within a denial's callbacks. A
comparison that fails the clock closes entries until it agrees. While a run trades the paired control reads its key's
permissions every hour: a failure (withdrawals on, IP restriction gone, unreadable) is journalled once
(`key_check_failed`) and a Telegram notice; the run goes on.

A run has an optional duration (none: it runs until stopped), counted from its first arming. SIGTERM or SIGINT (a host
restart, a release, `docker stop`) interrupts it instead of stopping it (design
`docs/plans/live-continuous-operation-design-20261110.zh.md` §3.4): working entries get their cancels, positions and
their exchange stops stay, and the runner records `interrupted` and exits 3. A STOP, a source failure or the lapsed
duration seen while an interruption still waits for its entries' cancels ends the run through the STOP path instead.
An armed run whose latest start ended with no ending event (`clean_stop`, `reconciled_flat`, `venue_flat`,
`reconcile_stopped`, `unresolved`) and no `STOP` file (or one asked for after a stop that ends the run was begun:
below), so also a killed runner, is started again as itself by the paired control, with the credential it was started
with, from the same native cache; at most four run launches an hour (the first start and three restarts), then the
control records `restart_limited` once and the user decides. A runner that ends by its own refusal or failure is not
interrupted, and its run is over: once armed, every such exit of a `run` records `unresolved` (with the refusal's
`code`), whether the final account read after a completed native exit failed or was not flat, a start again found no
native cache or changed account modes, or anything else raised; and the control never starts again a runner that
exited with status 1 or 2, even where it could write no event. A STOP or a lapsed duration seen after arming but
before the connected start is verified (a Stop pressed right after Start, or a start again after a release or restart
that outlasted the duration) is no refusal: the start builds no source if it had not yet, verifies the connected
account read and ends through the STOP path, `clean_stop` when the account is flat and `unresolved` only when that
read fails or the account is not flat. Two refusals of the first read give the start back instead, before anything is
built or written: a start again whose first account read fails (`LIVE_ACCOUNT_UNAVAILABLE`, after the bounded retries
of `engine.live_venue.READ_ATTEMPTS`), or whose read shows this clock outside the limits (`LIVE_CLOCK`; the limits are
unchanged), exits 3 with no event, and the control starts the run again within the same hourly limit. A first read
that succeeds is judged however long its retries took: a start again counts the read's 30 second age
(`LIVE_OBSERVATION_STALE`) from its last answer. The connected read of a start again, after its node has connected,
gives the start back too when it fails (`LIVE_ACCOUNT_UNAVAILABLE`) or has not ended after 30 seconds: the start ends
as an interruption, with `interrupted` and exit 3, within the same hourly limit; one that succeeds and is refused ends
the run, and a first start keeps ending `unresolved`. A socket disconnect before that read is verified does the same:
a start again ends as an interruption, unless a stop or failure came first, and a first start ends `unresolved`. While
the clock stays outside the limits the run stays `interrupted`: nothing checks its positions and stops, the control
records `restart_limited` each time the hourly limit keeps it from starting the run, and starts it again once the hour
allows; `live logs` shows the refused start. A read with no usable server time (`LIVE_ACCOUNT_RESPONSE`) ends the run.
Every other start of an armed run is refused `LIVE_COLD_RESTART`. A start again checks the clock and account modes: on
a flat account it builds the source, warms up and trades (event `resuming`); with anything open it holds (`resuming`
with `held`): no source, no entries, the account read every 30 seconds, until the account is flat (its stops, or a
close at Binance), when `venue_flat_while_held` ends that start with exit 3 and the next one trades. A flat read while
the native cache still holds a position (a stop's fill rc7's reconciliation dropped) first asks Binance natively for
each open order of the run, and the next read ends the hold: a stop's fill has closed the cache's position by then,
and after a close that was no order of the run's the next start ends `venue_flat`. STOP during a held start ends it as
`reconcile` does. Each step is a Telegram notice.

A start killed after it journalled a stop that ends the run (`stopping` with any reason but `interrupted` and
`rewarming`, in a start that traded) is started again only to finish that stop (`engine/live_stop.py`), also on a flat
account and by every later start until one ends the run: no source, no entries. Once the account is verified it takes
the STOP path with the begun stop's reason, through the run's registered identities: inherited entries are canceled,
positions closed for what Binance still holds, protective orders kept until flat. It ends `clean_stop` (failed when
the begun stop failed the run), `venue_flat` or `unresolved`; SIGTERM before the account is verified interrupts it
like any start; a connection that cannot be verified ends it `unresolved`, as any start's. The `STOP` file admits only
the start that finishes a begun stop, whatever its reason; it refuses every other start again. Telegram and the Live
page say that such a start only finishes the stop.

A held start checks what protects the positions it inherited, and says so (`engine/live_held.py`). When the hold
begins, when the node has connected and at each 30-second read, the same account read is judged: on each side of each
contract, the stops at Binance that close it (`STOP_MARKET`, `STOP`, `TRAILING_STOP_MARKET`, conditional or regular; a
take-profit is none) must hold at least the position's quantity. A change of the verdict is journalled with the read
beside it: `held_covered` (every position has its stops and no entry order is working; `holding` 0 when only orders
keep the account from flat), or `held_uncovered` with the `positions` short of stops, the `entries` (orders at Binance
that would open or add to a position) and `entries_kept`; an answer whose rows cannot be judged is `held_uncovered`
with `unreadable`, and a read that failed is read again. The held start also withdraws the entry orders it inherited
(`entry_cancel_requested`, reason `held`; a request that raises is `entry_cancel_failed`), repeated every 5 seconds
while the order stays open. An entry order still at Binance in a read begun after that is reported with
`entries_kept`. The check tells; it does not act: a held start places no stop and closes nothing, and the drawdown
brake does not run while it holds. It journals each instance's native order and position events as a trading start
does: an inherited stop that fills during the hold closes the position in the run's journal too. As in a start that
finishes a stop, a native rejection or denial of an inherited order fails the run: the hold then ends `unresolved`
instead of handing the run back to trade. The Live page and Telegram say what the latest check found, a position with
no stop in its own words.

An order whose submission Binance's answer did not settle (the answer, its user-stream events and the queries for it
all lost) stays SUBMITTED. From 10 s on the run asks Binance for it natively every 10 s and closes entries as
`unverified` until it is settled and two venue comparisons agree; an order Binance holds or filled settles at its own
state and fill as soon as a query is answered. One still SUBMITTED after 120 s fails the run through the STOP path
(`submission_unresolved`); the run is `unresolved`. A held start asks Binance for the SUBMITTED orders it inherited
too; a held start applies no 120 s bound. A hold that finds the account flat with such an order still SUBMITTED asks
for it before it ends.

STOP disables opening decisions, cancels owned opening orders, repeating the cancel every 5 seconds while one stays
open, waits for their final states and closes owned positions through Nautilus. Protective orders are retained until
flat. A clean stop requires the completed native state and a fresh exchange observation to agree. Unknown outcomes
retain the account slot and private originals. `reconcile` reopens the same native cache and queries the venue without
constructing the trading source. It does not resume arbitrary strategy callbacks or issue trading commands. A verified
flat reconciliation can release custody for a new, explicitly started run. `reconcile` first reads the whole account,
and again when it ends: with no position on any symbol and no open or conditional order, it records `venue_flat` and
releases the slot without a native match. This run's native records may lack the close, and the account snapshot in
its directory is the record. A run whose runners are all proven exited without `armed.json` or a `connecting` event
never constructed its source, so it placed no order: the paired controller releases the slot and `status` reports
`not_armed`. Its run-id cannot start again; use a new one. A runner that is still alive, a missing container or an
unknown launch keeps the slot. A manifest's format (`live-run-6`) binds the checks to the runner: an older image
refuses it before arming. 0.x keeps no compatibility between versions: a run an earlier version prepared stays on disk
under `runs/`, and no listing, release check or operation reads it; only its runner container, while still running,
keeps the account (`live/inventory.py`). A run without a credential version is unknown ownership and blocks credential
changes (`LIVE_CREDENTIAL_BUSY`). An ended run (`clean_stopped`, `reconciled_flat`, `venue_flat`, `not_armed`, or a
finished preflight) gives up its containers and network when the paired controller maintains it or another run starts:
their logs go to `containers/` in the run directory, where `logs` then reads them, and `lifecycle.jsonl` records the
result for `status`. An unresolved run, or any runner that has not exited, keeps everything `reconcile` needs. After a
removal `reconcile` is refused; a run that only preflighted may still `start` and gets a new network and egress.
Reconciliation accepts the retained account modes without requiring positive funds or an empty account.

## Demo

A run trades either the real Binance account (`live`) or [Binance Demo Trading](https://www.binance.com/en/demo-trading)
(`demo`): its own account, API keys, order book, prices and funding, on `demo-fapi.binance.com` and
`demo-fstream.binance.com` (Nautilus's `BinanceEnvironment.DEMO`). The Live page's Live/Demo switch picks the
environment: the key shown, saved, removed and checked, and the environment a prepared run uses, which its manifest
keeps (`config.environment`). Each environment keeps its own saved key versions and selection under
`credentials/<environment>/`; saving one never replaces the other, and a run binds a version of its own environment
only (`LIVE_CREDENTIAL_CHANGED` for the other's). The venue refuses the other environment's key as well: a demo key
in a live run at the key check on `api.binance.com` (`LIVE_KEY_UNVERIFIED`), a live key in a demo run at its first
signed read on `demo-fapi` (`LIVE_ACCOUNT_UNAVAILABLE`). Demo keys come from Binance Demo Trading's API Management. On a workstation an Agent's Demo key comes from `.env` ([below](#demo-on-a-workstation)).

A demo run goes through the same preparation, admission and runner as a live one: the closing history test, the
replay evidence at its wallet, the Paper reconciliation, the account modes, `TERMS_CHANGED`, the clock and every
order rule. Only these differ:

- Its trading, account reads, klines, funding and kline side connection use the demo hosts; its metrics, premium index and index price come from
  production (`fapi.binance.com`): demo serves no `futures/data` and has prices of its own. Its egress admits those three hosts alone,
  a live run's egress production's two.
- The key permission check is skipped: demo serves no `apiRestrictions` (`demo-api.binance.com` answers 404) and its
  keys reach no real funds.
- `TERMS_CHANGED` compares demo's instrument terms with the market's: on 2026-11-21 demo's BTCUSDT step was 0.0001
  against the archive's 0.001, so a BTCUSDT demo run is refused; ETHUSDT and SOLUSDT matched.
- It is labelled Demo on the Live page, in Telegram (`Demo run …`) and in the daily summary, which reports demo runs
  in their own section. `live compare` and the daily comparison (whose replays stay at each day's cut: `replay.held`) run as for a live run, but demo's prices and funding
  are not the archive's: the comparison says so (`note`) and is never evidence that Live and the replay agree.

### Demo on a workstation

An Agent runs demo trials with no step from the user on the workstation's own Demo-only control
([design](../docs/plans/live-demo-local-control-20261129.zh.md)): the same `live serve` on the service image the
workstation's compose runs, with its own private root under `$TRADE_DATA/live-demo`, never the release host's, so a
demo run never takes the real account's slot. It has no release binding; its authority is its own snapshot
(`live-demo-v1`), and it saves, removes and binds only `demo` keys and prepares and launches only `demo` runs
(`LIVE_DEMO_ONLY`). It runs as the release host's control does (root, every capability dropped but
`DAC_READ_SEARCH`), checked on Docker Desktop for macOS; its socket sits on a named volume.

```sh
python3 -m deploy.live_demo up                       # start or keep the control; save the .env Demo key
python3 -m deploy.live_demo request GET /api/live    # the Live page's API; a POST body on stdin
python3 -m deploy.live_demo down                     # stop and remove the control; its root and runs stay
```

`up` reads only `BINANCE_DEMO_API_KEY` and `BINANCE_DEMO_API_SECRET` from the main checkout's `.env` (no other line,
a production key's included) and hands them on stdin to the control's `credential_save` of `demo`, the path the
Live page's save takes; a selected Demo version already holding them is kept, and one a run still holds stays
selected. It prints the selected version's `credential_ref`, which a preparation names. The value never reaches
argv, the Docker environment, a log or the output, and is stored only in the root's credential store. The release
host's control never reads `.env`, and a `live` run binds only a version saved under `credentials/live/`. Then an
Agent prepares (`POST /api/live/runs`), preflights and starts (`POST /api/live/runs/<run>/<action>`) as the page does,
with the same checks (closing history test, replay evidence, Paper reconciliation on this workstation's Paper runs).

Use demo to rehearse the start path, orders, stops, restarts, stops and reconciliation before the real account
([trial checklist](../docs/plans/live-real-account-trial-0.5.zh.md)); fees and funding actually charged, the
available-balance basis, liquidation and real depth still need the real account.

## Evidence pack

Each Live run keeps what a replay of its source needs for comparison in `evidence/` of its private output
(`engine/live_evidence.py`), never the ledger:

- `market.jsonl`, the market rows Paper journals (`engine.realtime.MarketRows`): every one-minute bar the source
  received (`bar`; a longer period's klines are Binance's, which a replay's export holds), per contract and period the
  digest of each history its warm-up delivered (`warmup`: `bars`, `first_ts_event`, `last_ts_event`, `sha256`; period
  `FUNDING` for the funding settlements), Binance's time for each closed kline, one row per close (`kline_events`:
  `ts_event` and a `[symbol, ms after the close]` pair per contract), and its side connection's state
  (`kline_socket`), each metrics row it received (`metrics`: `ts_event` and the four values, a missing ratio null; it
  reached the source at `ts_event + 10 min`, or `+ 20 min` where it declares `METRICS = "1-HOUR"`), and each unsubscribe from a contract's metrics it followed
  (`metrics_unsubscribed`: `instrument_id`); the premium index's closes likewise (`premium_index`: `ts_event` and `close`, 5 min
  before it reached the source; `premium_index_unsubscribed`), and the index price's (`index_price`, `index_price_unsubscribed`). What arrives after a stop request reaches neither the source nor the
  file. Quotes, trades, MARKs and funding rates are not kept: `live compare` settles funding at Binance's published
  rates, and compares the metrics, premium index and index price rows with the archive's as a replay streams them, expecting none from an
  unsubscribe's `wall_ns` until the source receives one again.
- `reports-<ns>/`, written when the node stops in `run` and `reconcile`: `orders.csv`, `fills.csv`, `positions.csv`,
  `account.csv` and `order_events.jsonl.gz` from the native cache, through the same writers a replay uses
  (`engine.write_reports`). A reconciliation resumes the run's cache, so its reports cover the whole run;
  `account.csv` does too for a node that ran under an hour, and otherwise holds the last day of account states (the
  native purge above).

The account, its settings, the wallet and Binance's instrument terms and commission at start are the
`preflight-*.json` and `connected-account-*.json` observations beside it. Recording never changes the run: a failed
write journals `evidence_unavailable` once per part and the run goes on.

## Unresolved Live runs

`status` says `unresolved` when a run ended without proof that the account is flat: a failed check, a
rejected or failed close, a runner that failed or refused (exit status 1 or 2, with or without an `unresolved`
event), or a `reconcile` stopped before flat. A killed or interrupted
runner is not unresolved: the control starts it again, unless `STOP` was asked for and the runner had journalled no
begun stop to finish (see the restart rules above). A position may remain at Binance,
with or without its stop, and nothing will close it. When Telegram notifications are set up on the Live page,
the paired control sends a message within about ten seconds of seeing the run unresolved, but only from its
retained records and with no delivery guarantee: someone must still watch `status` for the whole of a real run and
act at once. `stop_reason` and `live logs` say what happened.

Five states leave a run without its strategy or its control though it is not `unresolved`; each is told once by
Telegram (`live/notify.py` `watch`). After a minute: its records cannot be read (a damaged line: keep them as
they are); or a declared input (`inputs/strategy.py` or `universe.json`) is missing, unreadable or changed (the
control neither starts it again nor reconciles it; it can be stopped, and once it has ended flat its slot is released and
other runs and releases go on again: put the original file back). After ten: Docker does not show its container; it was interrupted and the control's start is refused every
pass (the message names the refusal, such as `LIVE_KEY_UNVERIFIED` after the host's address changed); or it is up and
trading but has written no minute result. Check the position and its stop at Binance first.

1. If `status` says `running`, stop it (Stop on the Live page, or `live stop`) and wait until it no longer does.
2. At Binance, on the same account, close the position and cancel every open and conditional order, including the
   run's stops. Release needs the whole account flat: any other position or order keeps the slot.
3. Reconcile the account on the Live page (Reconcile account…). On a flat account it ends at once and `status` says
   `venue_flat`, with the slot released. If it finds anything open it observes without trading until the run's
   duration or a `live stop` (after any `live stop` of this run, at once), checks the account again and ends
   `unresolved`: act at Binance and reconcile again.

A run that is flat but failed (exit code 1) takes step 3 alone.

A run whose own journal (`out/events.jsonl`) ends in a line cut short, by a full disk or a power loss, is `unresolved`
too, and takes the same steps: the cut line may have been its end, so it never starts again. The reconciliation first
moves that line to `out/events.jsonl.cut-<observed_ns of the start that left it>`, kept as evidence, and only a flat account releases the slot. A
damaged line anywhere else, or in the control's own journals, is still refused (`LIVE_JOURNAL_UNAVAILABLE`), but while
the runner is up `status` says `running`; no comparison is made of such a journal.

Use one fixed private root for the configured account. The local lock cannot exclude manual trading or
another host. Keep its inputs, native cache, logs and lifecycle originals together; a dead container is
not evidence of a flat account. See [the implementation and storage decision](../docs/plans/binance-live.zh.md).
