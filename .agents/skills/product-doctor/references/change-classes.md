# Change classes

Class a change before choosing how it is accepted. Ask in order; the first yes decides:

1. Does it change the acceptance machinery itself ([experiment-acceptance.md](experiment-acceptance.md): objective U,
   pass rule "rule A", calibration; eval graders and pass bars)? → **M**
2. Does it change, remove or complete a written rule that steers what research chooses (the S rows, including a value
   a decision's statistic leaves undefined)? → **S**
3. Does it make code, a strategy source, data or the Agent meet a written rule, an owner decision or a venue fact?
   → **R**
4. Otherwise → **N**

R is accepted against the rule or fact it meets, never by U. A change with several parts is split; parts that cannot
be split take the strictest applicable acceptance and go to the owner.

| Class | Covers | Acceptance |
|---|---|---|
| S2 | Closing and acceptance rules: what is judged, veto/holdout/forward pass rules and their thresholds (development and holdout deflated Sharpe 0.5, every whole veto year's return at least 0), readings required, how data splits into development, veto, holdout and forward segments and their lengths | [Rule A](experiment-acceptance.md) experiment; a threshold change also needs the owner (AGENTS.md) |
| S3 | Statistics and stop rules a decision reads: progress statistics, multiple-testing counts, the deflated Sharpe and how its undefined values are filled | [Rule A](experiment-acceptance.md) experiment |
| S4 | Skill rules and budgets that steer choice (what to try, grids, trial caps, when to change approach or recommend); a new default reading or order the Agent sees that changes a choice and is not computed by the decision's own function | [Rule A](experiment-acceptance.md) experiment |
| S5 | Removing or relaxing any S rule | [Rule A](experiment-acceptance.md) experiment |
| M | experiment-acceptance.md (U, rule A, calibration), eval graders and pass bars | Owner approval, its own PR, evidence under `docs/plans/` |
| R1 | Product defect against a written rule (engine, fill model, ledger, CLI) | Reproducer fails before, passes after; replay-path changes also pass `engine/README.md`'s paired native replays |
| R2 | A validity or audit check added, changed or relaxed | Native or venue evidence; a relaxation keeps a negative control (what the venue also rejects stays refused); its effect on stored history measured before merge; if it invalidates runs, a remedy path (R6) and the same check for Paper/Live in the change or an open issue |
| R3 | Source defect detection and remedy: synthetic scenario replays, templates such as `passed_stop.py`, authoring rules that protect positions, handle denials, declare history | Catches each defect's smallest reproducer; clean on sources that handle the defect; on calm data the remedied replay equals the original; on the trigger path the source does what it claims (flat at the end, no denied orders) |
| R4 | A feasibility notice or Agent reading computed by the decision's own function (e.g. `closing_warmup`) | Agrees with the decision; refuses nothing |
| R5 | A refusal of defective sources only | R2 or R3 acceptance, plus zero refusals on correct sources |
| R6 | Re-judging stored history on a corrected image (e.g. `line history --runtime`) | Owner's word; the whole line, once; development reproduces on both images |
| R7 | The Agent made to follow an existing rule (skill text placement, a code guard) | Target eval case reaches its bar; no other case regresses; compliant flows lose nothing |
| R8 | Data and inference correctness (gaps, quote rule, market version) | Identity checks; partition rule unchanged; effect on stored history reported to the owner |
| R9 | Paper/Live parity with replay and its check cadence | Same input, same verdict in replay, Paper and loopback; weakening is the owner's |
| N1 | UI, docs and reports that only display, used by no rule or default Agent reading | Tests |
| N2 | Performance, caching, deploy, infrastructure, refactors | Same runs, same completions; affected evals for skill text |
| N3 | A new capability research may use (data, contracts, order types) | Correctness tests; a skill rule recommending it is S4 |
| N4 | Removing a refusal or requirement nothing reads | Its readers traced to none; the owner for the refusal |
