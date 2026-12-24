# Perspectives

A full audit exercises each line, recorded with `doctor.py run DIR ITEM OBJECT:SCENARIO`; brackets name the scenarios
that must run at least (`any`: one of the pass's choosing). Data that starts and ends together, one mode and the idle or
successful state alone leave an object unexamined: take the tracks that start apart, the modes that differ, what is
running, cut short and at a limit.

## Correctness

- **results** [market]: a read-only invariant scan over every contract of the active market.
- **flow** [single pool quotes metrics trades recovery daily mcp crosscheck klines mirror]: research end to end on a
  temporary ledger and market, `line select` to `line close` (also on quote execution, a strategy reading metrics or
  klines, and through the MCP service's tools), then Paper on a `ledger mirror` and `paper compare` (a pool candidate also started on its last replay's contracts and on
  `--universe pool`; a start whose simulated recovery runs; a running run past a UTC day boundary), then Live's research-side refusals, short windows, no credential and no run.
- **parity** [any]: one market history through replay, Paper and Live's adapter fakes.
- **research** [any]: noise, a true edge and a leaking strategy through the tests and verdicts; each line's history
  read through the product's read commands, never ad hoc SQL. Then what research produced, in this ledger
  and the last version line's (`ledger sql`, with `--line` for the latter, which writes nothing;
  `LINE_NOT_FETCHED`: name it unread):
  development winners against their holdout and history outcomes, the share of trials changing only constants,
  mechanism families repeated across lines and generations, invalid history segments by code. A pattern of the method
  or product not producing (winners failing the holdout together) is a finding with its counts and queries.
- **gates** [empty failed partial limit]: every admission, eligibility and refusal with a state never
  started, failed or cut short; one by a resource (memory, a slot) also over its limit with nothing running, over it
  beside a running run, exactly at it, and again once its use has changed (a reading kept from before). A stated reason or repair is tested in that state, not trusted, and a good
  case must pass.

## Failure

- **soak** [loopback paper import upgrade ledger ide mcp overview]: deployed-shape strategies on several contracts for accelerated
  hours on the loopback venue (`tests/live_loopback/`), sandbox Paper runs, one per kind of input a source may follow and one
  of a pool's size, the MCP service (its processes and temporary directory too), the IDE's overview service (`ide/overview`), and a market import of its largest month: memory, request weight against exchange limits, and resume after a pause (SIGTERM) and a kill; upgrade from the last tag and a version-line bump on a scratch host with real images, each step stopped and resumed.
- **logs** [any]: each deployed service's own log since the last audit (where `deploy/remote/README.md`'s Logs and the
  local compose say; not Live's private root): restarts, kills, and errors or warnings that repeat or grow, each
  traced to the code that wrote it; a log that starts later leaves the gap unexamined. A finding names a line's
  kind, count and time, never a Live or Paper record.

## Contracts

- **consumers** [ledger report cli ide paper live deploy mcp crosscheck agent overview]: one state through every reader; no stored column
  without a reader.
- **words** [any]: a document or help followed literally; published pages against the code they name.

## Scale

- **storage** [any]: backup restore and ledger rebuild on copies; growth per unit of use.
- **cost** [replay import reports ledger paper ide live export crosscheck mcp]: each long path at three or more sizes (`doctor.py cost`), and several at once in one
  service's memory and CPUs, on the engine sizes the product supports.

## Outside

- **external** [any]: what outside parties say now against what the product keeps or assumes,
  including terms and licences (legal questions go to the user).
- **security** [any]: what each process may reach, dependencies; no credential is read.

## Shape

- **structure** [any]: layers, cycles, native capability rebuilt, one change that touches many places.
- **size** [any]: net lines by area and type of change since the last audit, attributed to feature,
  guard, patch on patch, residue or bypass; counts alone show nothing: each patch on patch or residue named
  ends in a `remove` issue or the use that keeps it. A removal claim is a removal run
  ([slim.md](slim.md)).
- **value** [any]: what nobody uses, what the user asked for and never got; from use counts and their words.
- **governance** [any]: rules nothing enforces, copies that disagree, rules whose reason has gone.

## Use

- **pages** [empty records offline reload setup host dev-assets docs-site]: each IDE page in a real browser on its own
  `ide/ide.py serve` (also on a first start, `--setup`, as the release host serves it, `--execution-plane`, and from
  `--dev-assets`), never the user's, and the published docs site; the artifact is the drawn text. A wrong address can silently
  draw the first page with status 200, so check which page was drawn; judge at realistic density.
- **usability** [any]: keyboard, contrast, narrow screens, and a reader without context deciding
  from what is shown.
- **journey** [desktop phone]: on its own server as in **pages**, each task the user's words or `docs/plans/`
  name, walked from where the user arrives as a tree of steps: clicks and waits to what decides it (a number
  or an action); the page's gates against every refusal the server applies; whether what decides it is the most
  prominent thing on its page; what the task draws twice (unless a `docs/plans/` decision keeps it) or never uses. A shorter path over data the product already has is a finding. A stand-in
  backend serves the walk; what it stands in for stays unexamined.
- **agents** [any]: from transcripts, skills that did not fire, reports that claim more than was done,
  duplicated work.
- **burden** [any]: what the user was asked, made to decode or wait for.
- **delivery** [any]: what CI, release and merge cost and where they waited, failed or were
  repeated (GitHub's own records).

## Audit

- **checks** [any]: whether a test, eval or CI gate fails for a wrong product and passes a right one (a file's tests:
  `doctor.py mutate`; a surviving mutant is judged, then claimed, like any reading).
- **fixed** [any]: `doctor.py recheck`, telling whose test fails without them, on the code repairs of the closed
  issues and the old rows `docs/plans/doctor/index.zh.md` links, longest without a held comment; name the ones left.
- **self** [any]: what the user found first, rerun claims overturned, lenses that ran and found
  nothing for several audits (say so; `scan`'s `sources` and `lenses` count them).
