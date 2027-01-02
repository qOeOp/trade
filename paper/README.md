# Paper trading

`python -m engine.paper` runs one complete strategy source, constructed as a replay constructs it, in a Nautilus `LiveNode` on
live Binance USD-M public data (no key) with the Sandbox's simulated fills: the user's authorization covers exactly this, and
nothing else live ([design](../docs/plans/paper-trading-design.zh.md)). It refuses to start while any exchange credential
variable is in its environment (`PAPER_CREDENTIALS_PRESENT`), so start it with an allowlisted one, and without the run's
recovery binding (`recovery.json` beside the strategy file, which `paper start` writes) as `PAPER_RECOVERY_UNAVAILABLE`:

```bash
env -i PATH="$PATH" HOME="$HOME" TMPDIR="$TMPDIR" uv run --frozen python -m engine.paper \
  --strategy-file inputs/S.py --strategy-class C --strategy-sha256 H --symbols BTCUSDT \
  --universe inputs/universe.json --maker-fee 0.0002 --taker-fee 0.0005 --leverage 1 \
  --terms inputs/terms.json --output out
```

Design rationale, history and dated decisions:
[`docs/plans/paper-readme-rationale-20261214.zh.md`](../docs/plans/paper-readme-rationale-20261214.zh.md).

## Running

`python -m cli.main paper start|resume|stop|seal|list` runs it as the product does (`paper/runs.py`; `--help` has each
contract). The candidate's source is copied from the research ledger into the separate Paper database (`ledger/paper.sql`) and
the run declared there (`paper_run`). The runner container then starts on a Docker network of its own with no route out, beside
an egress proxy (`python -m engine.egress`) that tunnels to `fapi.binance.com` and `fstream.binance.com` on 443 alone. Docker
passes no host variable into either container. Runs are admitted by memory, not by count
([admission](../docs/plans/paper-admission-by-memory.zh.md), [host limits](../docs/plans/derived-host-limits-20261208.zh.md)),
one per source at a time.

Before any write `paper start` checks that the source can recover:

| Check | Refusal |
|---|---|
| its text names `PAPER_RECOVERY`, `on_save` and `on_load` (`candidate publish` checks the same) | `PAPER_RECOVERY_UNDECLARED` |
| replayed on its image over the market's last day, then again recovered at that day's close as Paper recovers it, its orders are the same (`engine.recovery`; a few minutes for the pool, under the lifecycle lock) | `PAPER_RECOVERY_DIVERGES` |
| if it declares `PAPER_RECOVERY = 1`: recovered so, it set no timer on its clock, and its subscriptions are those of the [Recovery](#recovery) section, made once in `on_start`. A source with `PAPER_RECOVERY = 0` still starts; its run is held after an interruption | `PAPER_RECOVERY_UNSUPPORTED` |
| that replay ends with a verdict | `PAPER_RECOVERY_UNCHECKED` |

## What differs from a replay

The Sandbox takes the replay's account, book type and bar ordering, and the given maker and taker rates. The strategy sees the
replay's cadence: the first MARK update of each minute and one funding update per settlement.

| Difference | `paper compare` names it |
|---|---|
| The Sandbox settles no funding; `events.jsonl` records each settlement with the positions it applies to, and the seal's readings add them. A source that sizes an entry from equity after a settlement it held a position over sizes it from more (a cost) or less (income) than its replay | `unbooked_funding` |
| Nautilus writes a live mark at its instrument's price precision, while a replay values a minute at the archive's MARK close. Only a difference that is exactly that rounding on the open positions counts | `mark_rounding` |
| A minute the run was down in | `paused` |
| A minute beside one in which the run received no mark of any contract, as when its computer slept, or at whose end its market connection was down: it is valued at marks from before the minute's end, or, just after a silence, from before it. A run with several market connections (many contracts) has no such cause for a lost one: its journal does not tell which contracts each serves. Only a difference that the archive's lowest and highest marks of the minute, and of the last one before the silence, can make on what each contract holds counts, and only where a later minute is away from any silence and would show one that lasts | `stale_marks` |
| What a held run no longer decided, the bars missing during the hold included | `held` |
| A bar the run never received, or received with other values than the archive's. Named only when one more replay, on the bars the run received, decides as the run did until the sides agree again; otherwise the difference stays `unexplained` | `missing_bar`, `bar_mismatch` |
| A bar still on its way when an order that differs was decided or filled. What follows on the contract is its `consequence`, but for what one more replay, with each bar when the run received it, still leaves once it agrees with the run on that first order: that is `unexplained`. The consequences stand where it does not agree there, as when several bars came at once, and where what it leaves is an entry's quantity alone, by any amount, while another contract still differs in it | `late_bar` |

The other causes are in `crosscheck/causes.py`; a difference none explains is `unexplained`, and no amount is tolerated.
One that is first in an entry's quantity alone, after another contract's explained difference, stays `unexplained`; the verdict
names that other difference, for the contracts share one account.

In a minute that trades under four size steps or stays flat at the previous close, a limit can fill in Paper on what an earlier
minute left, which the replay's cannot (`engine/fill.py`, #5317). The Sandbox takes no mark price, so an order triggered by the
MARK fires on the bars' last prices. It does not generate position IDs (`use_position_ids=False`, as Live's client): the execution engine gives each entry's position its `P-…` ID, which survives a
recovery, and the comparison masks the IDs.

A connection older than 23 hours is renewed natively in the middle of a minute, open positions or not, as Binance cuts it at 24:
a cut over a minute's last MARK would leave the minute's equity at an earlier one and the comparison `diverged`.

The daemon looks every 15 seconds for an egress proxy that stopped beside a running runner and starts it again; the bars missed until
then count as after any lost connection.

## How a run ends

| End | What happens |
|---|---|
| `paper stop` (the `STOP` file) or `--duration-seconds` | cancels the working orders, waits up to ten seconds for the cancels and stops the node; positions stay open, valued at their latest MARK in `summary.json`. The daemon seals it |
| SIGTERM or SIGINT, for a source that declares `PAPER_RECOVERY = 1`, or any other source while it holds a position | pauses without cancelling anything and publishes a checkpoint, from which the daemon resumes the same run ([Recovery](#recovery)). A flat source without the protocol ends as by `STOP` |
| a pause that cannot publish its checkpoint (a source timer, an entry waiting for its terms read, an order no checkpoint can restore, of a source with the protocol, an order's event that came after it had stopped, sources not started yet) | journals why (`PAPER_RECOVERY_UNAVAILABLE`); sealed |
| the disk refuses a write of the journal, `state.json`, the recovery marker or the failure receipts | the run stops instead of trading unrecorded (`PAPER_JOURNAL_WRITE_FAILED`, exit status 3); sealed, it cannot resume. The journal ends at the gap |
| the runner's Redis cache exited, or 5 PINGs in a row went unanswered over at least 30 seconds | `PAPER_CACHE_UNAVAILABLE`: working orders canceled, positions left open; sealed |
| an exception in the strategy (a callback, a timer of its own, its warm-up) | `PAPER_STRATEGY_FAILED` within about two seconds, as it ends a Live run: no further entry is sent, working orders are canceled, positions are left open; sealed. A recovery that has not started its sources yet leaves the restored orders as they are. The exceptions are in `runtime_failures.jsonl`. The run cannot be resumed: start a new one with the repaired strategy |
| an exception in the runner's own recording, fill model or one-second check | `PAPER_RECORDER_FAILED`, with its receipt in `runtime_failures.jsonl`: working orders canceled, positions left open; sealed. One that comes while a run pauses leaves the receipt alone, so the pause cannot publish its checkpoint and is sealed |
| a kill at the memory limit | `OUT_OF_MEMORY`; sealed, not resumed |
| any other interruption before its summary (a killed runner, a host crash) | the daemon resumes it from a clean checkpoint, else seals it |
| a held run is flat | `HELD_FLAT`, an ordinary end; sealed |

`paper seal` captures a run that ended by itself. How a run ended is a reason in `seal.json` (`RUNNER_EXIT_NONZERO`,
`SUMMARY_MISSING`, `REFUSED:<code>`, `STOPPED:<code>`, ...) and leaves the status `complete`; only evidence that cannot be
trusted (`SOURCE_MISMATCH`, `LEVERAGE_MISMATCH`, `EGRESS_DENIED`, or a runner that started and left no journal) seals `invalid`
(`crosscheck.run_journal.verdict`). The seal stores the exact journal bytes by UTC day, or, of a run with a recovery point, whole in files of about
16 MiB cut between lines (`events/native-<n>.jsonl.gz`),
the native order events, the egress and runner logs and `seal.json` ([stored fields](../docs/plans/stored-fields.zh.md)). The
recovery originals, `summary.json` and the csv reports stay on the run's disk and are not sealed: a sealed run cannot resume
(#5806).

## Recovery

A recovery keeps the same unsealed run, pinned image, inputs and native Redis cache; the daemon invokes `paper resume`, never a
replacement `paper start`. Missing or dirty checkpoints, changed inputs, unhandled journal tails, unsupported strategy state or
a missing original container refuse it and retain the account records. A source gets at most three recovery launches an hour.
The exact rules are in the docstrings of `engine/paper_session.py` and `engine/paper.py`; the design and evidence in
[`paper-native-recovery.zh.md`](../docs/plans/paper-native-recovery.zh.md).

**What a source must do** (`PAPER_RECOVERY = 1`):

- its `on_save` and `on_load` hooks own all private state; `on_start` re-establishes the minute subscription and the klines of
  the periods `WARMUP` declares (those of the run's other contracts too), without custom routing or dynamic changes. A recovery
  warms the source at its own T as a start does, then calls `on_load` with the saved state, then `on_start`;
- it uses no user timers, and does not rely on the native account's event count or history or on unsaved cache history;
- it holds only orders a checkpoint can restore: accepted (a STOP_LIMIT also triggered), not in flight, emulated, contingent,
  linked or partly filled; a LIMIT, STOP_MARKET, STOP_LIMIT, LIMIT_IF_TOUCHED or MARKET_IF_TOUCHED triggered by the last or the
  mark price, or a trailing stop with an activation price, not yet activated. While it holds any other unfinished order it
  cannot be resumed;
- its decisions do not depend on the order of bars of several contracts that end at the same instant, on the clock during
  `on_bar`, or on the native cache holding the bar: during a back-fill the clock reads T, the cache holds none of those klines,
  and an order sent on an earlier one may still be in flight.

**What a recovery checks.** No downtime trades or settlements are invented.

- **Restored orders.** It reads the interruption's one-minute klines and requires every restored order to be untouched by them
  (its trigger, limit or activation price not reached by a minute's high or low). A minute missing fails too. A GTD that expired
  while the run was down needs only the minutes up to its expiry and the last one, and its `OrderExpired` comes at the first
  live bar.
- **Back-fill.** A recovery that crossed a bucket boundary of a declared period hands the source Binance's klines it missed,
  after `on_start` and before any live data, in a replay's order. An order the source submits on one must be proven untouched
  from that bar's end up to T and must not have been marketable at its close, as every MARKET order, a position close included,
  is; otherwise it is not sent, and the recovery is refused.
- **Funding.** A recovery that crossed a settlement the source would not see is held instead (below); one that falls due after
  the node already runs the source refuses.

A failed check journals a `refusal` (`PAPER_RECOVERY_UNAVAILABLE`, naming the order and the minute) and stops the run as a pause
does, leaving the restored orders as they were, without a new checkpoint; the daemon seals it. The interruption shows in the
journal as the `resumed` line and the first live bar's `data_gap`. A closed kline pushed again is journalled as `bar_repeated`
and never reaches the source, as in Live. A resumed run's `reports/` are written as an uninterrupted run's.

**The start's first data.** Nautilus asks Binance for a stream once, and when the new connection it needs fails, it never comes. So
the node asks again, as in Live (`engine/warmup_venue.py`, `AGAIN`): for minutes 35 and 5 seconds before T, for mark prices and longer
klines also 10 and 30 seconds after it; Binance hears only of the streams that are missing. Minutes that are still missing do not come
in this run. From the close of the first minute no entry goes out until every contract that is `TRADING` has sent a mark price and a
minute since T: entries wait, unsent. If some still have not 115 seconds after T, the run's log names them, and entries of every contract
end `CANCELED`, each with an `entry_not_sent` row (`PAPER_FIRST_DATA_MISSING`, `reason` with the contracts), until their data comes: after
the second minute's close a waiting entry would fill later than a replay's. Live starts again there. Exits go on. A contract that halts
while it is waited for is not waited for again. An entry of the first minute itself, as in `on_start`, goes out at once, as a replay
fills it in that minute; Live denies it.

**A kline Binance never pushes.** The minutes can go on while the push of a longer kline is lost. A minute after its close the
source decides without it, and before that the journal gets a `kline_missing` row, one a run for each such kline
(`engine/paper_klines.py`; [decision](../docs/plans/paper-kline-missing-20261231.zh.md)). As in Live, no entry of any contract
then goes out, one already waiting for its terms read included: it ends `CANCELED`, with an `entry_not_sent` row
(`PAPER_KLINE_MISSING`). Exits go on and resting entries stay. What counts as missing is Live's rule (`engine.boundary.lost`): not
a kline of a contract that is delisted, not `TRADING`, or whose minutes stopped too. Once a halt is over, the kline of a close inside it
counts as missing if it has not come, however short the halt. Entries reopen when that kline comes, or the
next of its type, or its contract no longer trades. When the next one comes first, the source's history keeps the gap, a pause and
resume included if the source saved it with its state, and from the gap on the run no longer shows that Live would decide the same:
Live starts again on complete bars. `paper compare` gives a difference on the kline's own contract the cause `late_aggregate`, and
an entry not sent on another one `entry_gate` where nothing but the fill or the minute of waiting differs; any other stays `unexplained`, and
the verdict names the kline.

**Held runs.** A source without the protocol, or one whose interruption crossed such a settlement, is held after an
interruption while a position is open, as Live holds
([decision](../docs/plans/paper-recovery-open-orders-20261117.zh.md)): its source is never restored. A holder per contract
checks the restored orders as above, withdraws the inherited orders that are not reduce-only (the entries) and leaves the stops
and targets to the Sandbox. Once no position is open the run cancels what is left and stops with `HELD_FLAT`. STOP and the
duration end it as any run; another SIGTERM pauses it and it resumes held. Until it is flat its source starts no other run.

**A held position with no working stop stays held**: the holder places no order. The journal gets a `protection_gap` for it
after `resumed`, the listing names it (`unprotected`), the page marks the run "Unprotected position", and the release tick sends
one Telegram notice per position.

Whether a source declares the protocol is the runner's own verdict on the class it loaded
(`engine.recovery.declares_recovery`), journalled on the `started` line as `recovery_declared`; the page and `paper compare`
read it from there. A run without that key is never marked or taken as held.

## Starting on a remote machine

`POST /api/paper/remote/<machine>/runs` on this workstation's `paper serve` takes the body of a start here and runs
`paper start --remote <root>/<machine>` ([plan](../docs/plans/remote-machines-20261226.zh.md) §3). It prepares the start on this
workstation as for a run here, the recovery check included, on the runtime image the machine says it runs, then sends source,
universe membership and contract terms once. The machine reads no research ledger and no market for it: it checks what it was sent, its
memory and that the source has no run there, declares the run and starts it. The runner reads its warm-up from Binance itself.

- A machine whose version takes another form of start is refused before the check (`EXEC_MACHINE_VERSION`).
- Every start has an operation ID, and a machine declares one ID once. If the answer is lost, ask
  `GET /api/paper/remote/<machine>/starts?op_id=<id>`: `run` is its run, `starting` says it is still under way. Nothing sends it again.
  A start that failed after it was given an operation answers with its `operation_id`, also when the request named none; one
  refused before that (the version is already starting there, no such machine) names none, and nothing was sent.
  The page looks the start up by itself and says so; until the machine answers, the version starts nowhere else.
- Only a machine takes what another computer prepared. A computer that registers machines refuses it, and the IDE sends a machine
  no such request of the page's.
- The machine computes these runs' next month of membership itself, from Binance's public daily klines, as for a run here: it
  needs no market directory and no workstation once the run has started.
- A resume there compares the terms with the hash bound at the start (`inputs/recovery.json`).
- `/api/exec/remote/<machine>/paper/runs/<id>/stream` is the run's stream, which the IDE reads over SSH in parts
  (`/api/paper/runs/<id>/part`).

## Comparing with the replay

- **While it runs (Gate B, [plan](../docs/plans/paper-parity-gates-20261207.zh.md)).** After the UTC day boundary of each run
  day 1, 2, 4, 8, 16, … `paper serve` runs `paper compare --preliminary --until D+10min` on each running run. The verdict
  (`parity`: agrees, diverged, failed, waiting) is a working copy that `paper list`, the IDE and the release's notices read; a
  run that diverged is not compared again.
- **Before the archive (`--preliminary`).** `crosscheck.preliminary` makes a market directory from the market's files, in the
  service's own file system (`TRADE_LOCKS`, else the comparison's `--output`) and gone when it ends, and adds what Binance's public REST gives for the missing minutes, stopping at the first rate limit
  instead of waiting it out. Nothing reaches the market directory. The result says `data_source: rest`; the comparison on the
  archive stays the one that counts, so replay again once the market covers the run.
- **A sealed run of a registered remote machine**
  ([plan](../docs/plans/remote-execution-ssh-20261220.zh.md) §5) is compared on this workstation:
  `POST /api/paper/remote/<machine>/runs/<id>/compare` on its `paper serve` (`--remote`, where machines are registered:
  [Remote machines](../deploy/README.md#remote-machines)) runs `paper compare --remote <root>/<machine> --paper-id <id>`, which reads the run's records back over SSH (`paper/remote.py`), checks every
  size and SHA-256 (`PAPER_REMOTE_UNREAD` otherwise) and compares them on this workstation's market. Nothing reaches a ledger.
