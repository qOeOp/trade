# Agent rules

External Agents choose research questions and methods. This repository supplies the skills, the
contracts code enforces (Dolt research ledger, digest-pinned OCI runtime) and published Nautilus.
Rules, architecture and decisions: the research-chain site (`docs/rd/`, https://qoeop.github.io/trade/).
Functions and skills: the code and `.agents/skills/`.

## Needs the user's explicit authority

Stop and ask, naming what is refused now and what the change allows, before:

- Anything on the real Binance account: starting a `live` run, placing, changing or cancelling an
  order, reading or saving an exchange credential, changing account settings. The user starts each
  real-account run. Agents may build Live code and run Binance Demo (`python3 -m deploy.live_demo up`,
  `live/README.md` "Demo") without reading the key; a demo is never evidence of Live/replay parity.
  Test faults and long runs against the loopback venue (`tests/live_loopback/`). Paper needs no
  authority; research never uses a credential.
- Reading any credential other than the research data keys `research-sources` names (read one value
  inside the command that uses it; never source, print or store `.env`), `dolt/service.json`, or a
  running IDE's home page.
- Destructive writes: resetting the ledger; rewriting or deleting published records, stored runs,
  sealed artifacts, backups, retained images, canonical Catalog inputs or receipts.
- Creating or switching the active ledger or market (`--kind active`, the active profile). The owner
  starting the `release` workflow for a new line is the authority for its cutover
  (`docs/plans/data-generation-in-release-20261123.zh.md`).
- Weakening an existing refusal or audit check, or changing the closing rule's thresholds. Fixing
  defects and adding guards need none; removing a false refusal of a case the check's own stated
  contract already allows is a defect fix.
- Adding a stored field (see Code or Agent).
- Docker Desktop, deployment services, host processes or host configuration.
- Changing the project's fonts (PP Supply Mono and its fallbacks).
- Tagging a release (`vX.Y.Z`).

## Code or Agent

- Product code only for a trust boundary, a fix to an existing defect, or what an Agent cannot do
  (atomic writes, concurrency, permissions). Everything else, strategy source and `/tmp` scripts
  included, is Agent work guided by a skill.
- Nautilus owns orders, fills, settlement, risk and account state; build no parallel engine,
  ledger, strategy language, scheduler or research workflow.
- A stored field needs an independent sub-agent review (consumer, independent fact, why existing
  data cannot express it), a decision under `docs/plans/`, then the user's approval.

## Changing the research process

Every change is classed first by product-doctor's change classes
(`.agents/skills/product-doctor/references/change-classes.md`), which also fix each class's
acceptance. Selection rules (its class S: closing and acceptance rules, data
partitions, statistics and stop rules a decision reads, skill rules and budgets that steer choice)
change only after a preregistered, paired experiment beats the current process: objective, cells,
pass rule and smallest detectable improvement fixed before the run; any simulation calibrated to
the ledger's history. The pass rule and the calibration requirements are those stated in
product-doctor's `references/experiment-acceptance.md`, the only place they are written. An
underpowered result is inconclusive: no change, issue stays open. A failed change is not made;
record it on its issue and under `docs/plans/`. Exceptions, by the owner's decision without an
experiment: fixed deflated-Sharpe closing gates replace the user's two targets (2026-12-20; recheck
them by this rule once the ledger's closing data allows, #5352), the holdout gate counts the looks of
earlier version lines' ledgers (2026-12-25), and a closed line is judged on the trials up to its
closing commit (2026-12-29, #6689, #6585); later changes take this rule.
Trading methods inside a strategy are research content, not covered here.

## Where things go

- Persistent research data: the Dolt ledger (with `dolt_backup` and, once the user connects one, DoltHub
  copies) and the market directory (raw Binance data, rebuilt by its code). Treat the ledger as public:
  it is once it has a DoltHub copy, and one kept on the user's computer only can be published later with
  its whole history. It holds only what a replay cannot give back, each fact once, nothing derived or proof-only (receipts, hashes);
  of a third-party video only its identity, hashes and quoted excerpts; `docs/rd/design-ledger.zh.mdx`
  lists the kinds. Everything else is a `/tmp` working copy.
- Paper and Live execution records never reach the ledger, DoltHub or Git; nor do strategy bodies
  or experiment receipts.
- Tests, demos and trials write only to `ledger temp`; the active ledger is append-only and written
  only through `python -m cli.main` in the service image (the Atelier research tools): a checkout's
  writes to it are refused.
- Findings: English `agent-finding` issues. Designs and plans: `docs/plans/`. Skills:
  `.agents/skills/` (runtime content only; how to change one: `.agents/README.md`).

## Nautilus and parity

- Check Nautilus APIs against the version in `uv.lock` and `engine/`; probe uncertain behavior natively.
- Behavior-preserving changes that can alter replay output are accepted only by the paired native
  replays in `engine/README.md`; green tests are not parity. Code that only reads replay results is
  accepted by probes over those results.

## Checks and PRs

- Tests: affected modules while developing (`uv run --frozen python -m unittest <module>`); the full
  `uv run --frozen python .github/scripts/run-tests.py` on the final tree and after a rebase that
  changed product code.
- Wait on CI with one background watch, never polling loops.
- Skill text is product code (`.agents/README.md`).
- Issues and PRs in English, quoting the user's decisions verbatim; PRs follow the template and
  report only checks actually run. A PR that fixes only some items of an umbrella issue says
  `Refs #n`, not `Fixes #n`.
- Before a product-code PR, a fresh sub-agent given only base, branch and description runs
  product-doctor's change check; the body states the net growth it reports.
- Every PR is based on `main`, never stacked. A merge is not a release (`deploy/remote/README.md`, "How a version
  reaches the host").
- Until 1.0 no compatibility with earlier versions; a breaking change's `changelog.d/` entry says
  what the upgrade drops; no code reads or migrates an earlier format.
- A doctor-finding fix follows product-doctor's `references/record.md` and changes only its own eval case;
  a grader change is its own PR.
