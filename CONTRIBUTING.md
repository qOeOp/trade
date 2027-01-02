# Contributing

This is a self-hosted research product run by one operator ([`README.md`](README.md#before-you-start)). Most changes
come from Agents working for that operator; outside pull requests are read, but nothing is promised.
[`AGENTS.md`](AGENTS.md) is the rulebook for every change, by a person or an Agent: what needs the owner's
authority, when product code is warranted at all, where data goes, and how changes are checked. Read it first;
this page only lists the mechanics.

## Issues

Use a template under **Issues → New issue**: a bug report needs the version or commit, what you ran and what you
saw. Report a vulnerability privately as [`SECURITY.md`](SECURITY.md) says, never in an issue. Issues are public
and indexed: leave out credentials, tokens and Live or Paper execution records.

## Pull requests

- Base every pull request on `main`, one root cause each; never stack one on another, since the quality checks run
  only for pull requests into `main` or a release branch.
- Fill in [`.github/pull_request_template.md`](.github/pull_request_template.md). The title is
  `type(scope): description` with one lowercase scope; check it with
  `bash .github/scripts/validate-pr-title.sh "<title>"`. Report only checks you actually ran.
- A change of behavior or interface adds one file under `changelog.d/`, named after the branch;
  never edit `CHANGELOG.md` ([how](CHANGELOG.md#unreleased)).
- Skill text under `.agents/skills/` is product code: follow [`.agents/README.md`](.agents/README.md).
- Merging is not releasing; a version tag (`vX.Y.Z`) is the owner's call, every time ([how a version is
  released](deploy/remote/README.md#how-a-version-reaches-the-host)).

## Checks

You need a `git clone` (a ZIP has no revision for runs to record), Docker with a linux/arm64 or linux/amd64 engine,
Python 3.14 and [uv](https://docs.astral.sh/uv/):

```bash
uv sync --frozen
uv run --frozen python .github/scripts/run-tests.py   # the tests, several processes at once, as CI runs them
uv run --frozen ruff check .
uv run --frozen mypy
```

The Dolt integration tests need the pinned Dolt binary and skip without it ([`ledger/README.md`](ledger/README.md#profiles)). A change
that should preserve replay behavior is accepted only by the paired native replays in
[`engine/README.md`](engine/README.md#paired-acceptance), not by green tests.

Web code (`ide/web`; in `ide/overview` also run `npm test`):

```bash
cd ide/web && npm ci && npm run check
```

The documentation site (`docs-site/`, the text in `docs/`): `npm ci --prefix docs-site && npm run build --prefix docs-site`; the
static export is `docs-site/out`.

## Repository map

| Path | Holds |
|---|---|
| [`AGENTS.md`](AGENTS.md) | the Agent rules: authority, when to write product code, where things go |
| [`.agents/`](.agents/README.md) | the skills an Agent loads on demand, and an eval suite for each |
| [`cli/`](cli/) | the command line: `<noun> <verb>` commands, each printing one JSON result or a coded refusal |
| [`mcp_service/`](mcp_service/) | the same commands as MCP tools, which research uses |
| [`entry/`](entry/), [`deploy/atelier/`](deploy/atelier/README.md) | the plugin users install and the entry container it starts |
| [`engine/`](engine/README.md) | the native replay and its audit, Paper's and Live's runners, and the build inputs of their images (`engine/runtime/`) |
| [`ledger/`](ledger/README.md) | the research ledger and Paper's database, and the Dolt service |
| [`registration/`](registration/), [`replay/`](replay/), [`report/`](report/) | registration and admission; the one replay entry; evidence qualification and the report readers |
| [`runtime/`](runtime/) | the runtime image's identity and the isolated container command |
| [`market/`](market/README.md) | the Binance market directory, its monthly universe and the export to Nautilus Catalogs |
| [`paper/`](paper/README.md), [`live/`](live/README.md), [`crosscheck/`](crosscheck/) | Paper; Live; the comparison with a replay that both share |
| [`ide/`](ide/README.md) | the local web page |
| [`deploy/`](deploy/README.md), [`deploy/remote/`](deploy/remote/README.md) | the deployment, and what a server adds |
| [`shared/`](shared/) | profiles, coded refusals and paths the packages share |
| [`docs/operator/`](docs/operator/README.md) | the manual for the person who runs it |
| [`docs/rd/`](docs/rd/), [`docs/plans/`](docs/plans/) | the site's chapters (Chinese); design decisions and notes, each dated, where the code wins if they differ |
