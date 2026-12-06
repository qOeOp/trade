# Agent rules

External Agents choose research questions and methods. This repository supplies the skills, the
contracts enforced by code (Dolt research ledger, digest-pinned OCI runtime) and published Nautilus.
The research-chain site (sources in `docs/rd/`, published at https://qoeop.github.io/trade/) holds the rules, architecture and decisions; read functions and skills from the code and `.agents/skills/`.

## Needs the user's explicit authority

The user's reserved actions for research (real orders, destructive writes, the active ledger or
market, weakening checks or changing the two research targets, credentials, host configuration) and
where research data goes are in `.agents/skills/research-start/references/authority.md`, which
`CLAUDE.md` imports; read it at the start of every session. `trade`, which skills, `--help` and refusals
name, is `uv run --frozen trade` in this checkout (the same as `python -m cli.main`). The engineering items below add to it.
Stop and ask before any of these:

- Changing the project's fonts. PP Supply Mono is the default for Latin text and numbers in the
  IDE and research-chain site. Keep the existing font assets, family order, and glyph fallbacks.
  Do not replace, remove, or override them, even for a redesign, refactor, or licensing fix,
  without the user's explicit approval for that font change. Report any issue to the user first.
- Live trials. The user starts each run from the Live page (`live serve` control, `engine.live`
  runner); an Agent builds and changes Live code, and each real-account trial needs its own scope
  from the user, who starts it. An Agent may
  run Live trials on Binance Demo Trading (the `demo` environment, `live/README.md` "Demo") with the
  Demo key the product loads from the main checkout's `.env` (`python3 -m deploy.live_demo up`, a
  workstation control that admits only `demo`); the Agent never reads, prints or stores the value;
  a demo comparison is never evidence that Live and the replay agree. Faults and long runs are tested offline against the
  loopback venue (`tests/live_loopback/`), not on an account. Paper
  (`engine.paper`: Binance public data, Nautilus Sandbox fills, no credential) needs no authority.
- The active ledger has one exception: for a version of a new line (a new minor version before 1.0, a new major
  one from 1.0), the owner starting the `release` workflow with it is the authority for the cutover
  `deploy/update.sh` and the release host's tick then perform: archive the old ledger and start the line's new one
  as the active ledger; the workstation's new ledger rewrites DoltHub `main` (a force push) only after `main` is
  pushed to the old line's archive branch and that branch's head is verified (`docs/plans/data-generation-in-release-20261123.zh.md`,
  `docs/plans/main-is-the-ledger-in-use-20261123.zh.md`).
- Weakening a check covers code, tests, configuration and skills. (Fixing verified defects, adding missing validation/refusal guards, and scheduled full-auto
  product-doctor runs outside the remaining irreversible redlines above do not require per-issue
  authority.)
- A deployment's own services (authority.md) are the `trade-ide` compose services and the remote host's.
- Adding a stored field (a ledger or record column, table or stored value): ask for each field after
  the review and record that Code or Agent requires.
- Tagging a release (`vX.Y.Z`): only a tag on a checked `main` commit reaches the remote host, and
  each one is the user's call (`CHANGELOG.md`).

Ask in plain terms: name the kind of change (product code and its PR, ledger records, a stored
field, configuration), what is refused now and what the change will allow, and any way to reach
the goal without it.

## Code or Agent

- Add product code (records, replay, shared tools) only for a trust boundary (otherwise the Agent
  grades its own work), a fix to an existing defect, or something an Agent cannot do (atomic writes,
  concurrency, permissions). Everything else is Agent work guided by a skill; strategy source and
  `/tmp` scripts are Agent work, not product code.
- Nautilus owns orders, fills, settlement, risk and account state. Do not build a parallel engine,
  ledger, strategy language, scheduler or research workflow.
- Before adding a stored field, get an independent sub-agent review (its consumer, the independent
  fact, why existing fields, relations or derivation cannot express it) and record the decision
  under `docs/plans/`.

## Where things go

- Research data: authority.md; `docs/rd/design-ledger.zh.mdx` lists the kinds the ledger holds.
  Execution records are the remote host's `paper` database and Live's private root.
- Product and workbench findings: `docs/plans/`. Skills: `.agents/skills/` only (`.claude/skills` is
  a symlink to it), holding runtime content only; evals and how to change a skill: `.agents/README.md`.

## Nautilus and parity

- Check Nautilus APIs against the version pinned in `uv.lock` and the code in `engine/`; probe
  uncertain behavior natively.
- A change that should preserve behavior is accepted only by the paired native replays in
  `engine/README.md` (Paired acceptance); a clean exit or green tests is not parity.

## Checks and PRs

- Code changes: `uv run --frozen python .github/scripts/run-tests.py` (the tests `unittest discover` finds, one
  process per module, several at once, as CI runs them; Dolt integration tests: `README.md`).
- Skill text is product code: a skill change follows `.agents/README.md`.
- All GitHub issues and pull requests (titles, bodies, and comments) are written in English; quote a
  user's decision verbatim as said.
- A PR's title and body follow `.github/pull_request_template.md`; the body reports only checks
  actually run.
- Before a PR that changes product code is opened, a fresh sub-agent given only its base, branch and description
  runs product-doctor's change check, whose rule says which findings the PR fixes; the PR body states the net growth
  it reports.
- Base every PR on `main`; never stack one PR on another, since the quality checks run only for
  PRs into `main`.
- A merge is not a release; `deploy/remote/README.md` says what a release switches and what stays.
- Until 1.0, a version keeps no compatibility with earlier ones. A breaking change says in its `changelog.d/`
  entry (`CHANGELOG.md` says how) what the upgrade drops. No code reads, migrates or special-cases an earlier format of runs, profiles, graphs or
  ledgers; old research restarts on a new ledger.
- A fix for a doctor finding follows product-doctor's `references/record.md` (Issues). It adds or
  changes only its own finding's eval case and leaves every other grader alone; a grader change is
  its own PR.
