# Forward citations and the filter 2x2: two preregistered experiments (2026-12-12)

状态：历史记录（#5328 的两项预注册实验；A 未通过不加，B 的规则已写进 research-round `attribution.md`，2026-12-14 核对）。

Issue #5328. Both experiments followed AGENTS.md "Changing the research process": a preregistration
fixed before the run, paired arms, and fresh blinded judges. Inputs were read-only: the public
DoltHub copy for v0.4–v0.6 and `ledger sql` for v0.7.

## A. Forward-citation query (research-sources): failed, not added

- Sample: 8 hypotheses, each the earliest registration of one of the 8 base source bundles that
  cites papers in `rationale.external`.
- Arms: the stored bundle alone, or the bundle plus one OpenAlex `cites:W` query per core paper,
  filtered to cost, replication, decay and critique terms, 8 results each.
- Judges: 3 per arm.
- Pass rule: at least 1 majority source-support verdict changes because of a forward result, and
  mis-cited support does not increase.
- Result: no majority verdict changed in any of the 8 cases. Forward results were cited as
  contrary evidence in 7 cases, but each bundle's own papers had already set the verdict.

## B. Winner/loser 2x2 before a filter (research-round attribution): passed, added

- Sample: 7 historical cases. Each added a single filter motivated by a losing slice, its
  condition can be computed from the control trial's `run_cycle` rows plus market funding and
  klines, and its later outcome is stored. 3 filters were later falsified and 4 were kept.
- Arms: the same diagnosis and proposal, with or without the rule and the case's 2x2 (condition
  hits among winning and losing cycles, with summed PnL).
- Judges: 3 per arm, each answering ADOPT or NOT for every case.

| Arm | Falsified filters adopted | Kept filters passed over |
|---|---|---|
| Without the rule | 4 of 9 | 9 of 12 |
| With the rule | 3 of 9 | 6 of 12 |

- The preregistered pass rule, verbatim: "Pass only if: with-rule falsified picks < without-rule
  falsified picks (out of 9 each), and with-rule NOT on kept cases <= without-rule (out of 12
  each)." Both conditions hold, so the rule passed. The full preregistration and the per-case 2x2
  table are on #5328.
- Per case, with the rule judges:
  - rejected the 10M volume floor, which was later falsified (from 3/3 adopt to 0/3);
  - adopted the post-loss cooldown, which was later kept (from 0/3 to 3/3);
  - adopted the funding-sign gate, which was later falsified (from 1/3 to 3/3), a per-case
    regression that the aggregate pass rule absorbs. Its blocked
    cycles net a loss on the diagnosed run, yet it lost when replayed.
- The 2x2 helps decide, but does not settle the decision on its own.
- The margin on falsified adoptions is a single judge decision.

The rule, added to `research-round/references/attribution.md`: before proposing a filter or gate
from a slice, report how many of the diagnosed run's winning and losing trades its condition hits,
with each group's summed PnL.
