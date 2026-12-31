# The release list

The trust root of the distributed product
([distribution plan](../docs/plans/product-distribution-20261208.zh.md) §7, §15.2, §15.3): which versions were
released, and the images each one runs. The entry container reads it (`entry/releases.py`; the services reach no
network): it checks by it that the services run the newest release of their line before research writes, and
upgrades them to that release by starting its `TRADE_SERVICE_IMAGE` as the setup container with the entry, without
`withdrawn`, as the release to install. It reads the list whole and refuses one not of this format. The IDE shows
a newer version by it (`ide/research_graph/released.py`). CI reads it
for the release host: `release-ready` withholds a withdrawn version on `deploy-ready`
([README](remote/README.md#withdrawing-a-version)).

## Where

`releases.json` at the root of `main` in the public repository
[`qOeOp/atelier`](https://github.com/qOeOp/atelier), read as
`https://raw.githubusercontent.com/qOeOp/atelier/main/releases.json` with no credential.

## Format

```json
{
  "releases": [
    {
      "version": "0.9.0",
      "revision": "<40 hex>",
      "line": "v0.9",
      "TRADE_IDE_IMAGE": "ghcr.io/qoeop/trade-ide@sha256:<64 hex>",
      "TRADE_SERVICE_IMAGE": "ghcr.io/qoeop/trade-service@sha256:<64 hex>",
      "TRADE_RUNTIME_IMAGE": "ghcr.io/qoeop/trade-runtime@sha256:<64 hex>",
      "withdrawn": false
    }
  ]
}
```

- The object has only `releases`. One entry per released version, in version order, each version once. An entry has
  exactly these seven fields, in this order: `version`, `revision` and `line`, the env keys of a deployment's
  images (`deploy/images.py`), then `withdrawn`.
- `version`: the version, `X.Y.Z`, as its tag `vX.Y.Z` in `qOeOp/trade` names it.
- `revision`: the commit of `qOeOp/trade` the version was released on, the one its IDE and service images were
  built from.
- `line`: the version's line, `v0.<minor>` before 1.0 and `v<major>` from 1.0 (`deploy/generation.py`, `line`). A
  line is one ledger; moving to a later line ends the current line's ledger and needs the user's confirmation.
- `TRADE_IDE_IMAGE`, `TRADE_SERVICE_IMAGE`, `TRADE_RUNTIME_IMAGE`: each image by its index digest, the
  multi-platform index (linux/amd64 and linux/arm64) CI built and tested, whose amd64 image is the one the release
  channel admitted for the version (`deploy-ready`, `{image, service, runtime}`). The runtime is the execution runtime
  Paper runs on; its build can be older than `revision`, when its inputs did not change since.
- `withdrawn`: `true` for a version nobody should run any more. A withdrawn version is never a target of an upgrade
  and is not the newest release of its line; the entries around it are unchanged.

The newest release of a line is its last entry that is not withdrawn.

## Who writes it

The release workflow (`.github/workflows/release.yml`, job `atelier`), right after it creates a version's GitHub
release: it resolves each admitted image's index, adds the version's entry in its place with `withdrawn: false` and pushes
`main` of `qOeOp/atelier`, never forced (`deploy/release_list.py`). It refuses a list it cannot parse whole, keeps
every listed entry as it is and refuses a version below the newest listed one of its line. Rerunning the job for a listed version
with the same commit and images changes nothing. It pushes with the deploy key the secret `ATELIER_DEPLOY_KEY` holds (a
write key of `qOeOp/atelier` only), and a release does not start without it.

Withdrawing a version is the owner's decision: start the `release` workflow with the version and `withdraw` checked
(`gh workflow run release.yml -f version=X.Y.Z -f withdraw=true`). It releases nothing: it sets that entry's
`withdrawn` to `true` and puts back the plugin of the newest version that is not withdrawn, from the commit that
released it there. It refuses a version the list does not hold.
It then starts `release-ready`, which keeps the release host off the version.

## The plugin

The same push writes the Claude Code plugin beside the list, from [`deploy/atelier/`](atelier/): the marketplace
(`.claude-plugin/marketplace.json`) and the plugin `atelier` (`plugins/atelier/`). Its MCP server `research` runs
`docker run -i --rm` of the released commit's entry image by index digest, with the Docker connection the user
configures (default `/var/run/docker.sock`). Its one skill calls the status tool before work, and checks Docker
and the entry image when that tool is missing or does not answer; the rules (plan §8) are in the entry's server instructions (`entry/rules.py`). Research skills are
not in it: the services serve them. One plugin serves every line: its entry moves services by the list within their own
line, and to a later one only when the user confirms. Every file but `releases.json` is that of the newest listed version that is not
withdrawn: a release of an earlier line leaves the plugin as it is (its own is one commit in the history), a withdrawal puts back that version's (with none left, it stays). Install it with
`/plugin marketplace add qOeOp/atelier` and `/plugin install atelier@atelier`.
