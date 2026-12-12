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
  Each real-account trial needs its own scope from the user. Test faults and long runs against the
  loopback venue (`tests/live_loopback/`). Paper needs no authority; research never uses a credential.
- Reading any credential (browser cookies included) other than the research data keys
  `research-sources` names (read one value inside the command that uses it; never source, print,
  log or store `.env` or a value), `dolt/service.json`, or a running IDE's home page.
- Destructive writes: resetting the ledger; rewriting or deleting published records, stored runs,
  sealed artifacts, backups, retained images, canonical Catalog inputs or receipts.
- Creating or switching the active ledger or market (`--kind active`, the active profile). The owner
  starting the `release` workflow for a new line is the authority for its cutover; its DoltHub
  force push only after the old `main` is pushed to the line's archive branch and that head verified
  (`docs/plans/data-generation-in-release-20261123.zh.md`).
- Weakening an existing refusal or audit check in code, tests, configuration or a skill, including
  to get past a failing check, or changing the user's two research targets (maximum drawdown,
  minimum annual return; win rate is a report dimension, not a target). Fixing defects and adding
  guards need none.
- Adding a stored field (see Code or Agent).
- Starting, stopping or restarting Docker Desktop or deployment services, terminating a host
  process, or changing host configuration (Docker or system settings, credential helpers, network
  path, installing or upgrading host tools).
- Changing the project's fonts: PP Supply Mono's assets, family order and glyph fallbacks stay as
  they are, even for a redesign, refactor or licensing fix; report any issue to the user first.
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

Gates, thresholds, targets, progress statistics, stop rules and skill rules that steer research
change only after a preregistered, paired experiment beats the current process: objective, cells,
pass rule and smallest detectable improvement fixed before the run; any simulation calibrated to
the ledger's history and containing the effect sought; no criterion lost, at least one strictly
gained. A paper or a plausible argument motivates an experiment; it does not replace one. An underpowered result is inconclusive: no change, issue stays open. A failed change is
not made; record it on its issue and under `docs/plans/`. Trading methods inside a strategy are
research content, not covered here. Method: `docs/plans/research-acceptance-without-user-targets-20261212.zh.md` (§9A).

## Where things go

- Persistent research data: the Dolt ledger (with `dolt_backup` and DoltHub copies) and the market
  directory (raw Binance data, rebuilt by its code). The ledger is public and holds only what a
  replay cannot give back, each fact once, nothing derived or proof-only (receipts, hashes);
  of a third-party video only its identity, hashes and quoted excerpts; `docs/rd/design-ledger.zh.mdx`
  lists the kinds. Everything else is a `/tmp` working copy.
- Paper and Live execution records never reach the ledger, DoltHub or Git; nor do strategy bodies
  or experiment receipts.
- Tests, demos and trials write only to `ledger temp`; the active ledger is append-only and written
  only through `python -m cli.main`.
- Findings: English `agent-finding` issues. Designs and plans: `docs/plans/`. Skills:
  `.agents/skills/` (runtime content only; how to change one: `.agents/README.md`).

## Nautilus and parity

- Check Nautilus APIs against the version in `uv.lock` and `engine/`; probe uncertain behavior natively.
- Behavior-preserving changes are accepted only by the paired native replays in `engine/README.md`;
  green tests are not parity.

## Checks and PRs

- Tests: affected modules while developing (`uv run --frozen python -m unittest <module>`); the full
  `uv run --frozen python .github/scripts/run-tests.py` on the final tree and after a rebase that
  changed product code.
- Wait on CI with one background watch, never polling loops.
- Skill text is product code (`.agents/README.md`).
- Issues and PRs in English, quoting the user's decisions verbatim; PRs follow the template and
  report only checks actually run.
- Before a product-code PR, a fresh sub-agent given only base, branch and description runs
  product-doctor's change check; the body states the net growth it reports.
- Every PR is based on `main`, never stacked. A merge is not a release (`deploy/remote/README.md`).
- Until 1.0 no compatibility with earlier versions; a breaking change's `changelog.d/` entry says
  what the upgrade drops; no code reads or migrates an earlier format.
- A doctor-finding fix follows product-doctor's `references/record.md` and changes only its own eval case;
  a grader change is its own PR.
