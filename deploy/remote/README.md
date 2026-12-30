# Remote Paper

**Who this is for.** The automatic release below (CD) serves the author's own deployment only. Its source repository
(`qOeOp/trade`), image names (`ghcr.io/qoeop/trade-*`) and `deploy-ready` channel are written into
`deploy/release_host.py` and `.github/scripts/release-ready.cjs` on purpose and are not settings: a host that installs it
follows the author's versions. Another operator runs the base deployment ([`deploy/README.md`](../README.md)) and updates it
by hand, or forks the repository and changes those names in the fork.

Design rationale, history and dated decisions:
[`docs/plans/deploy-remote-readme-rationale-20261214.zh.md`](../../docs/plans/deploy-remote-readme-rationale-20261214.zh.md).

## How a version reaches the host

The host runs the Web, its Live control and the Paper controller (no research: it stays on the workstation). A merge to
`main` is not a release: only a version tag ([Releasing a version](#releasing-a-version)) moves this host, and each version is
released by its own control code ([Release control code](#release-control-code)).

- **Admission.** `release-ready` in GitHub Actions checks the source's push workflows (except `docs-pages`) and third-party
  checks and appends `{revision,image,service,runtime}`, the exact tested digests, to two branches: `main-ready` for every
  `main` build (no host reads it), and `deploy-ready`, which this host reads, only for the commit of the highest version tag
  that `main` contains and, for hosts that stay on an earlier line, of that line's highest while it has a branch
  `release/0.N` ([Fixing an earlier line](#fixing-an-earlier-line)). Such a record goes in behind the highest version's,
  which is repeated after it, so the branch's newest record never goes back to an older version. A runtime carries forward only when its complete
  build inputs match; without a match a null image withholds admission
  ([runtime pairing](../../docs/plans/runtime-release-pairing.zh.md)).
- **Tick.** `trade-release.timer` polls that public channel every two minutes, with no key or token. One version moves Web,
  Live control and Paper controller together, or none of them, under one journal (`transaction.json`).
- **Switch.** The candidate Paper controller warms unrouted beside the routed one. The Web is replaced in place, so the remote
  pages are out until the candidate answers (seconds to minutes): it must answer its line list (`/api/lines`) and its service
  health, and the protected containers (the ledger, the Docker API proxy, Paper runners) must be unchanged. The Web route is
  the commit; the Paper API moves right after it, under the same Live account lock. A failure before the commit rolls the Web
  back and marks the version failed; an interruption after it finishes the Paper switch on recovery. Nothing probes the public
  sign-in or watches Paper data advance after the switch.
- **What a release leaves alone.** Paper runner and egress containers, checkpoint originals and their image. 0.x keeps no
  compatibility between versions: a new controller does not read or migrate a run an earlier version left in another format;
  it stays on disk. The long-lived compose services follow later ([Compose services](#compose-services)).

The release plane reads these host paths; the install steps below make the first two:

| Path | What it is | Made by |
|---|---|---|
| `/etc/trade/remote.env` | the deployment settings (`env.example`), read by every compose command | the operator, before installing |
| `/opt/trade-app` | a checkout from which the operator installs the release plane (steps 3 to 6 below) and reinstalls its launcher, unit and timer; the release never reads it | the operator, before installing |
| `/opt/trade-release` | the launcher `trade-release-tick` and the bootstrap copy of `deploy/*.py` | `install-release.sh` |
| `/var/lib/trade-release` | release state, including `router/active.json`, and each control's code and compose definition under `control/` | `install-release.sh`, then the release control |

Publication status: `systemctl list-timers trade-release.timer` and `journalctl -u trade-release.service`.

| What happened | What the tick does |
|---|---|
| the version failed, or a tick finds its transaction interrupted | undoes it (a pending transaction is recovered before any new selection) and leaves a marker in `/var/lib/trade-release/failed/`, so the timer never loops on it. To retry after fixing the cause, delete the marker: the next tick removes that revision's stopped candidates and creates them again |
| the host stopped it: a protected container restarted or changed, too little memory, a Live run that started, a [new data generation](#a-version-that-starts-a-new-data-generation) | undoes it, marks nothing, sends one notice with the reason and tries again next tick |
| an image pull fails | tries again after 10, 30 and 60 seconds, within 800 seconds in all, then fails; the notice names the image and kind of reason, Docker's words are in the journal |
| `paper-transaction.json` from an earlier version exists | stops for the operator ([An earlier version's Paper journal](#an-earlier-versions-paper-journal)) |

After a settled tick the two newest good containers of each kind (Web, Paper controller, Live control) and the newest failed
one stay; older stopped ones, and images no container uses, are removed, except those of a version that waits. Running
containers, the active routes, runs, ledger records and market inputs are never pruned.

### Withdrawing a version

Starting the `release` workflow with a version and `withdraw` ([the release list](../release-list.md)) also keeps this host
off that version: `release-ready` appends an empty record for a withdrawn newest version, so no later build of `main` admits
it again.

- A host that has not switched to it never does (a release still being prepared stops before its commit) and stays on its
  version until a later one is admitted. It does not go to an earlier version by itself.
- A host already running it keeps running it, and Paper and Live go on. While the record is empty a tick no longer recreates
  compose services. The next admitted version replaces it; to leave it sooner, [return to the previous version by
  hand](#returning-to-the-previous-version-by-hand).
- Withdrawing the newest version of an earlier line that has a branch `release/0.N` does the same for the hosts that stay on
  that line. Withdrawing any other older version changes nothing here: `release-ready` records nothing for it.

When the release list cannot be read, `release-ready` fails and `deploy-ready` stays as it is; its next run decides.

### Releasing a version

Before a release that changes setup, the entry, the services' definition or Paper's containers, rehearse it: `gh
workflow run rehearse-setup.yml` installs the newest released version on throwaway runners and moves it to `main`'s images,
with a ledger and an open Paper run (about 13 minutes; [`rehearse-setup.py`](../../.github/scripts/rehearse-setup.py)). It
publishes nothing. With `-f later_line=true` the version starts a new line and the move is the confirmed cutover.

To release, start the `release` workflow (Actions, release, Run workflow, or `gh workflow run release.yml -f version=X.Y.Z`)
with a version above the released ones of its line and of earlier lines. Starting it is the owner's release decision, and everything after is automatic:

1. It opens the bump pull request (the version in `pyproject.toml` and `uv.lock`; `changelog-release.py` moves every
   `changelog.d/` entry under the version) and sets it to merge once its checks pass.
2. It waits until that commit's checks and tested artifacts admit it, then creates the GitHub release `vX.Y.Z` on it, which
   creates the tag, and appends the version to the [release list](../release-list.md) in `qOeOp/atelier`.
3. It wakes `release-ready`, which admits the version and records a GitHub deployment to `production`; the host switches on
   its next tick. A version on a commit behind the one the host runs is ignored.

It needs the `RELEASE_TOKEN` and `ATELIER_DEPLOY_KEY` secrets and does not start without both
([`release.yml`](../../.github/workflows/release.yml) says which token and why). A commit that changes only documentation
builds no image and is never admitted: when nothing is left to bump, the workflow releases the newest commit at or before
`main`'s that built the product images. A bump always builds them, so a version started again also carries what merged since
it was raised, the skills included. A commit whose service image pairs with no replay runtime is not released: the workflow
stops and says so.

A version's **line** is `v0.<minor>` before 1.0 and `v<major>` from 1.0; patch versions share it. The line is raised exactly
when the previous version's ledger can no longer be used, and a new line starts a new data generation (below). Starting the
workflow for a new line is also the owner's authority for its new ledger. The workflow refuses a patch version that changes a
schema generation (`SCHEMA_VERSION` or `PAPER_SCHEMA_VERSION` in `ledger/db.py`) or the universe rule (`RULE` in
`market/universe.py`), or whose entries hold a breaking Paper change (a `- Breaking` entry that names Paper), since a version
of the same line keeps open Paper runs going (`.github/scripts/release-generation.py`).

### Fixing an earlier line

Once `main` carries a change that only a later line may release, fixes of the released line come from its branch
`release/0.N`. Every line can have one; `release` then refuses that line's versions on `main`.

1. Cut it from the line's newest tag with a first commit of its own (an empty one will do), pushed together: pushed at the
   tag itself, the version's commit would be checked again and withheld meanwhile. v0.9.11 has none of this, so `release/0.9`
   starts with the change that added it. The owner extends the repository's two rulesets for `main` to the branch, so that its
   pull requests need the same checks.
2. Merge the fix to `main` first, then cherry-pick it in a pull request based on `release/0.N`. What only that line needs goes
   there alone. The fix's `changelog.d/` entry goes with it.
3. Start `release` on it: `gh workflow run release.yml --ref release/0.N -f version=0.N.P`. It does what it does on `main`,
   then opens a pull request that takes the version's commit into `main`'s history without changing a file, merged as a merge
   commit. Only then do `release-ready` and the hosts admit the version. When that job failed, rerun the failed jobs.

A commit there passes the same checks as one on `main`; a failed one opens no issue (`main-red`), the release just stops on
it. The branch starts on the replay image its line's newest release runs
on and keeps it until a fix changes a replay input. The version gets its GitHub release, its place in the release list
and its record on `deploy-ready`; "latest", the plugin and what a new host installs stay the newest line's.

### A version that starts a new data generation

**From 0.9.11 a host stays on its line.** Its control neither hands over to a version of a later line nor releases it, and
says so in one notice. Everything else goes on: Live and Paper are supervised, notices are sent, and a patch of its line,
admitted before that version or [after it](#fixing-an-earlier-line), is installed once Live is idle. 0.10 is reached by
installing the host again. The rest of this section therefore applies only to a control already of the new line.

`TRADE_RESEARCH_ORIGIN` names one DoltHub repository whose `main` is always the ledger in use; an earlier line's ledger is
kept as the branch of that line's name, and a ledger's line is the tag `line/<line>` on its first commit
([main](../../docs/plans/main-is-the-ledger-in-use-20261123.zh.md)). The mirror fetches `main` alone. A workstation makes and
publishes the new line's ledger when its own update reaches the version ([Updating](../README.md#updating)); this host then
follows by itself, and nobody moves it by hand
([design](../../docs/plans/data-generation-in-release-20261123.zh.md)). A candidate of an earlier line, a mirror without a line
tag or a mirror of another repository fails the tick; a mirror that has not fetched `main` yet waits.

The release waits, changing nothing and marking nothing failed, with one notice that says why, until all of these hold:

- `main` holds a ledger of that version's line and schema generation, and the branch named after the mirror's line holds the
  mirror's head (both read through DoltHub's public API);
- the old generation's Paper runs are sealed and no Paper runner container runs. Once the condition above holds the tick ends
  them itself, as the Paper page's Stop does, with one notice per run: working orders cancelled, positions valued at their last
  mark, then sealed into the Paper database the archive keeps. They cannot resume in the new generation;
- no Paper operation is in progress, once Paper's writes are paused;
- Live is idle, asked inside the account lock, which the cutover holds. A Live run is never stopped for it.

Then, a step a tick, with Paper's writes paused:

1. It stops `ledger` and `market-import` and archives what the ledger service left into
   `$TRADE_DATA/archive/<UTC time>-<revision>/`: `$TRADE_DATA/dolt`, `ledgers` and `dolt-backups` by rename, the
   `atelier-dolt-data` volume as `trade-dolt-data.tgz` (the Paper database included, without the research mirror, which DoltHub
   keeps), and only then removes the volume.
2. It starts the ledger from the version's own definition (an empty Paper database; the old one is not read), starts market
   import again if it ran, and checks that the version reads the new ledger.
3. It removes every other archive it named, so only the previous generation's stays, and releases the version as any other;
   until then the routed earlier version cannot read the new ledger.

The market directory stays as it is, unless its members were recorded under another universe rule or the version's line stores
held months differently (`market/directory.py` `stale`): then it is archived too, and market import, started even if it was
stopped, builds it anew from `TRADE_MARKET_ARGS`. Until it has, Paper refuses windows the market does not cover.

`/var/lib/trade-release/generation.json` records the step: every tick takes the next one before it recovers or releases
anything, never archiving twice, and one that would archive again after a crash waits for the same conditions first. The
journal stays until a version's Web release commits; until then a failed release rolls back to the earlier version, which
cannot read the new ledger. Watch it with `journalctl -u trade-release.service` (`Starting line`,
`Archived the ledger's data`, `Data generation cutover started`, `Data generation cutover done`) and the notices.

### Compose services

The long-lived compose services follow the version the release committed
([design](../../docs/plans/release-moves-ledger-mirror-20261116.zh.md)): on the first settled tick after a commit, each one
that runs is compared with what that version's own compose definition creates and recreated when they differ. The definition is
`deploy/compose.yaml`, `deploy/remote/*.yaml`, the `Caddyfile` and `oauth2-proxy.cfg` as the version's service image carries
them, copied into `control/<revision>/deploy/`, so a version's command, mounts and settings arrive with it and need no operator
step. A service that differs only by what the env file changed since is left until a version recreates it, and one that is
stopped or absent (market import before step 5 below) is never started.

| Service | What a recreate interrupts |
|---|---|
| `ledger` (`ledger mirror`) | ledger reads of the Web, Paper controller and Live control, shortly; the databases survive in `$TRADE_DATA/dolt` and the `atelier-dolt-data` volume. A comparison running on the Paper page fails and can be started again |
| `market-import` | its round |
| `exec` | Paper and Live over SSH, for seconds |
| `docker-api` | the Paper controller's Docker calls (`RUNTIME_UNAVAILABLE`); running runs go on, since their containers never call the proxy |
| `ide-router`, `paper-router` | the IDE or its Paper API, for seconds |
| `oauth2`, `edge` | login and HTTPS, for seconds |

- **When.** It waits, and the tick says why, until no Paper run is starting, stopping, or ended or unsealed, and Live is idle
  inside the account lock, held during the moves. Running Paper runs do not hold it back. The ledger must pass its health check
  within 10 minutes and every other service still run 30 seconds later; then the routed Web and Paper controller must answer,
  and the public API still refuse without login, within 3 minutes.
- **On a failure** each touched service whose image a variable names (`ledger`, `market-import`, `exec`, `docker-api`) goes
  back to the image it ran before, and the tick fails. A service changed only by its definition stays on it, since the previous
  one may be gone. A service put back is moved again an hour later, at most three moves a version; an operator's own recreate
  within two hours of the release counts the same.
- **Drift.** After the last move a notice names each service left on another image or definition; it stays until the next
  version. To move one by hand, name the active version's images (`python3 -m deploy.images --revision <revision> --env
  /etc/trade/remote.env`) and run `compose up -d --no-deps <service>` (`--profile local-research-import` for market import)
  with the second `compose` function under [Installing a host](#installing-a-host) (files under
  `/var/lib/trade-release/control/current/deploy/`).

A `compose up` of the install's two files starts only the ledger, the Docker API proxy, OAuth2 Proxy and `edge` (`ide` and
`paper` there are workstation-only); it never updates the Web or Paper. The env file keeps the image of the host's install:
name the routed version's images in it the same way before any whole-project `compose up`, or compose puts the ledger back on
the older image.

### Live control pairing

Every release pairs a Live control with its Web, one that changes only Web paths included; the operator installs nothing for
it. Each revision gets `live/<revision>/configuration.json` (what the host gives the control: the custody root, the research
reader's profile, the market directory mounted read-only, the admitted runtime and its socket) and `live/<revision>/socket/`.
See the [storage and locking decision](../../docs/plans/live-web-control.zh.md).

- **Trust.** Web mounts only that socket directory, read-only; Paper and the browser never mount the custody root. The control
  runs as root with every capability dropped but `DAC_READ_SEARCH`, with the host Docker socket, no TCP listener, no
  frontend-network membership and a 768 MiB memory cap: a privileged Docker controller, not a hostile-code sandbox. A run's
  runner and egress containers have no capabilities at all and write only their own root-owned run directories. No API key,
  secret or strategy file is staged on the host by an operator.
- **Custody root.** `/var/lib/trade-release/live-root` (`LIVE_ROOT` below), the only Live root, outside `TRADE_DATA`, the Paper
  directories and Git; it never moves. A new host's install creates it once, mode 0700 and owned by root, with its empty
  `account.lock` (0600). A root or lock with another owner or mode, a symbolic link or a missing lock is refused and never
  repaired or recreated, and the release keeps the current pair.
- **A release waits until Live is idle**: no run holds account custody and every runner it started is seen. It is asked inside
  the account lock (`live release-inspect`) before anything is prepared, before the journal and at commit. While Live is busy or
  unresolved, a read holds the lock or the inspection fails, the current pair stays and the next tick asks again.
- **Earlier runs.** A new control does not take over, read or migrate a run an earlier version prepared; it stays under
  `runs/`, and while its runner container still runs the account counts as unavailable, as it does for a run whose strategy or
  universe file is missing or changed until that run is proven over.
- **During the update** reads and STOP remain available and new effect-producing Live requests wait for a committed owner.
  Existing runners are never restarted for publication. Once the route is committed, still inside that lock, every other
  control is stopped. Pairing does not query a venue, read a key, arm a strategy or change account settings.

Operators then use the **Live** page in the authenticated IDE ([`live/README.md`](../../live/README.md)). The page is only a
controller: closing it does not stop a strategy. **Request stop** remains available while a start response is pending or
observations cannot refresh. Wait for native terminal evidence and account reconciliation; a recorded control request alone
does not prove a fill or a flat account. Use explicit request recovery for an uncertain response instead of submitting another
start.

The page's settings dialog also sets up Telegram: create a bot with @BotFather, send it any message, then save its token. The
control binds the one private chat that messaged the bot and keeps both in `LIVE_ROOT/notify/telegram.json` (0600). It then
sends run starts and ends, fills, runs needing attention and a daily summary after 00:00 UTC, each run notice ending with the
run's page (`https://<TRADE_DOMAIN>/?live=<run_id>`).

### Notices

The release tick sends to the same chat, from the host, what fails outside Live (`deploy/notices.py`):

| About | Sent when |
|---|---|
| the tick | it failed; one that timed out (75 minutes), was killed or failed outside its own notices is told by `trade-release-failed.service`, once until a tick succeeds |
| the admitted version | it waits for a host condition, for Live that became busy during the release, or for its new data generation (Live included); each Paper run its cutover ends. Also, once, that a version of a later line is out, which this host does not install. A release that finds Live already busy waits without a notice: see the journal |
| the routed Web | it does not answer, or its Live control's or Paper controller's health fails through the router |
| each long-lived compose service (`ledger`, `market-import`, `exec`, `docker-api`, `ide-router`, `paper-router`, `oauth2`, `edge`) | its container exists and is not running, is unhealthy, was killed out of memory, or restarted (at 1, 2, 4, ... restarts); not while a cutover has some stopped |
| a Paper run | it stopped and could not resume; it ended by itself; it runs without a bar for 30 minutes; it is held with a position no working stop protects; its comparison with the replay diverged, failed twice in a row or waited past a boundary |
| the research ledger | its publish has failed for 30 minutes, or its origin history changed elsewhere (not while the version of a new line waits) |
| the Paper database | its backup has failed for 30 minutes |
| the disk of `TRADE_DATA` or the release state | less than 10 GiB free (again only after it was back above 15 GiB) |
| the routed version, once each | `vX.Y.Z live: N/N services on <revision>` with the Web revisions kept for a return by hand, what the tick cleaned and the `failed/` markers, or each part that differs from the admitted record; an installed file that differs from the version's own copy |

Each is sent once while it lasts and again only after it cleared; `/var/lib/trade-release/notices.json` records what was sent.
While that file cannot be saved (a full disk), one message says so and later notices are only in the tick's log. Without a
saved token nothing is sent, and a host that is down or cannot reach Telegram sends nothing.

## Installing a host

This overlay puts the IDE and Paper behind Caddy HTTPS and OAuth2 Proxy. Only members of one GitHub team get in; neither
organization membership, an email domain nor the page's CSRF token grants login. Only ports 80 and 443 are published. Paper,
Dolt, OAuth2 Proxy and Docker remain internal.

Use a native Linux **amd64** host (only amd64 images are admitted) with Docker Engine and the Compose plugin 2.28 or newer
(`!reset`, `!override` and `config --environment`), `python3` 3.12 or newer and `git`; no `uv`. Ubuntu 26.04's packages
qualify.

Paper runs are admitted by memory, not by count
([paper-admission-by-memory](../../docs/plans/paper-admission-by-memory.zh.md)), one per source; the controller derives the
room from the host ([derived-host-limits](../../docs/plans/derived-host-limits-20261208.zh.md)). `TRADE_PAPER_MEMORY` (a size
such as `4g`) in `/etc/trade/remote.env` only caps it further, from the next admitted version's controller; leave it empty
unless you want that. The example's 2 GiB ledger cap is a candidate, not a tested capacity result; do not change an existing
deployment's cap without evaluating its load.

1. Choose the server, retain its public IPv4, and point your `TRADE_DOMAIN` to it, and any `TRADE_DOMAIN_ALIASES`, which
   redirect to it. Check inbound HTTPS and the container's actual public egress independently. Permit ports 80/443 for ACME and
   HTTPS; do not expose 8765, 8767, 13330 or the Docker API.
2. Register a GitHub OAuth App with homepage `https://<TRADE_DOMAIN>` and callback
   `https://<TRADE_DOMAIN>/oauth2/callback`; it can stay on your own account. Make a GitHub organization (a free one is
   enough) and a team in it, add the people allowed in, and set `TRADE_GITHUB_ORG` and `TRADE_GITHUB_TEAM` to the
   organization's login and the team's slug, and `TRADE_GITHUB_CLIENT_ID` to the app's client ID. A new organization restricts
   OAuth App access, and until it approves this app every login is refused: as its owner, open the organization's
   **Settings**, **Third-party Access**, **OAuth app policy**, then **Review** and **Grant access** next to the app. People are
   then added and removed on GitHub with no server change; a removed member's session lasts until it expires
   (`cookie_expire`, 8 hours). Use this dedicated OAuth App, not an exchange API key or a GitHub personal access token.
3. As root, put a checkout at `/opt/trade-app` and the settings at `/etc/trade/remote.env`, then set the
   values in it. The commands below run from `/opt/trade-app`.

   ```sh
   git clone https://github.com/qOeOp/trade /opt/trade-app && cd /opt/trade-app
   install -d -m 700 /etc/trade /srv/trade-private
   install -m 600 deploy/remote/env.example /etc/trade/remote.env
   ```

   Put the OAuth client secret in the file `TRADE_GITHUB_CLIENT_SECRET_FILE` names (with an editor, not on a
   command line), and a base64url-encoded random 32-byte cookie secret, with no trailing newline, in the
   `TRADE_OAUTH_COOKIE_SECRET_FILE` one. Make both mode 0400 and owned by `TRADE_UID:TRADE_GID`. Keep them out of
   Git, logs and the public ledger; OAuth2 Proxy alone mounts them. Keep `DOCKER_SOCK` at the example's
   `/var/run/docker.sock`: the Docker API proxy mounts it, and the release control and the Live control use that path.

   ```sh
   python3 -c 'import base64, os, sys; sys.stdout.write(base64.urlsafe_b64encode(os.urandom(32)).decode())' \
     > /srv/trade-private/oauth-cookie-secret
   chown 1000:1000 /srv/trade-private/github-client-secret /srv/trade-private/oauth-cookie-secret
   chmod 400 /srv/trade-private/github-client-secret /srv/trade-private/oauth-cookie-secret
   ```

   Name the admitted images in that file: `python3 -m deploy.images --env /etc/trade/remote.env`
   ([Image versions](../README.md#image-versions)).
4. Make the data directories under `TRADE_DATA`, owned by `TRADE_UID:TRADE_GID` (here the example's
   `/srv/trade` and 1000). Docker would make a missing one owned by root, which the ledger cannot write,
   and a release cannot bind mount a missing market directory into the Paper controller and Live.

   ```sh
   install -d -m 755 -o 1000 -g 1000 /srv/trade /srv/trade/dolt /srv/trade/dolt/paper /srv/trade/ledgers \
     /srv/trade/dolt-backups /srv/trade/market
   install -d -m 700 -o 1000 -g 1000 /srv/trade/paper-tmp
   ```

   `TRADE_RESEARCH_ORIGIN` must name a research ledger already published from a workstation
   ([First start](../README.md#first-start)); `ledger mirror` fetches its `main` without a key, never publishes, and creates a
   separate, empty `paper` execution database (`ledger/paper.sql`).
5. Start the ledger, the Docker API proxy, OAuth2 Proxy and `edge`. Relative compose paths are resolved against
   `deploy/compose.yaml`, the first compose file. `up` waits until the mirror has fetched the research ledger.

   ```sh
   compose() {
     docker compose --env-file /etc/trade/remote.env -f deploy/compose.yaml -f deploy/remote/compose.yaml "$@"
   }
   compose config --quiet
   compose pull
   compose up -d --wait
   ```

   Paper and Live read the market directory, and a Paper start refuses a window its universe does not
   cover. Fill it with the existing importer, the directory's only writer: check that Binance answers from
   this host, put the range in `TRADE_MARKET_ARGS` in `/etc/trade/remote.env` ([What the market range
   costs](../README.md#what-the-market-range-costs); start the bars a month before the first month Paper runs
   in, since the first imported month has no members), then start it with its profile. Do not copy a
   workstation's research cache.

   ```sh
   curl -sS -o /dev/null -w '%{http_code}\n' https://fapi.binance.com/fapi/v1/time
   compose --profile local-research-import up -d --no-deps market-import
   ```

6. Wait until `deploy-ready` admits a version: its newest record has a non-null image and names
   that tag's commit (`git log -p origin/deploy-ready -- release.json`, `git tag --points-at <revision>`). If step 3
   named images before the version was admitted, run its `deploy.images` again. Then run `sh deploy/remote/install-exec.sh`
   ([Execution over SSH](#execution-over-ssh), step 1) and `sh deploy/remote/install-release.sh`, as root from
   `/opt/trade-app`. The second hands control to the admitted version, starts the execution interface and the internal routers,
   waits until the first release is ready behind the login, and enables `trade-release.timer`. It stops at the first failure;
   remove the `trade-release-*` containers and the `router` and `paper-router` directories under `/var/lib/trade-release` it
   left, then run it again.

From then on, every compose command names the active control's definition:

```sh
compose() {
  d=/var/lib/trade-release/control/current/deploy
  docker compose --env-file /etc/trade/remote.env -f $d/compose.yaml -f $d/remote/compose.yaml \
    -f $d/remote/cd.compose.yaml -f $d/remote/paper-cd.compose.yaml --profile exec "$@"
}
```

### Login and HTTPS

Caddy manages certificates in its own volumes. Keep those volumes on updates. OAuth2 Proxy keeps encrypted sessions in secure
HttpOnly cookies and does not pass provider tokens or user headers into the IDE. `/api/…` returns 401 when login expires, a
full page navigation uses GitHub login, and an expired login does not stop a Paper process. After login, the same-origin/CSRF
checks still apply to start, stop and resume.

Do not enable skip-auth routes, wildcard GitHub membership or public origin ports. The internal Docker API
proxy checks create bodies, but a controller it serves can still win a symlink race and bind mount a host path
([measured](../../docs/plans/paper-compose-deployment.zh.md)), so that controller remains a trust boundary.
Before exposing a host to untrusted strategy authors, validate a rootless execution host. Team membership does not isolate
hostile users from one another; the team is for trusted operators only.

Acceptance requires: unauthenticated page/API/SSE denial, a GitHub user outside the team denied (a member of the organization
outside the team included), a team member admitted, expired login does not stop runners, source/host/CSRF checks still hold,
logs in the host journal, and a native checkpoint resume using the same run. Config validation alone is not an actual GitHub
callback/HTTPS test.

### Research mirror and Paper database

The mirror syncs from DoltHub at start and every 60 s; no page starts a sync, and no browser request can choose an origin or
database. DoltHub itself trails the writing ledger by up to its service's 5-minute publish round, unless that host runs
`ledger publish`. An error keeps the previously displayed version and shows in the sync status. Paper captures the selected
strategy's exact source and required parent inputs into its own database before launch, so research updates do not replace
running inputs. No execution writes are pushed to research.

The databases share a Dolt process. The Paper controller sees only what the mirror writes for it (`--controllers`): the Paper
database's writer and reader and the research reader, never the service administrator or a DoltHub key. This is separation of
business data paths, not containment of a compromised controller. Execution records and native originals need persistent disk
and separate backup; their `isolated` profile prevents DoltHub publication. See
[`remote-paper-data-split.zh.md`](../../docs/plans/remote-paper-data-split.zh.md).

## Logs

The owner's workstation reaches this host as `ssh trade-release`, an alias in its `~/.ssh/config` that names the host, user and
key; the address and key stay out of this repository. An Agent there reads with it (`journalctl`, `systemctl status`,
`docker ps`, `docker logs`, `docker inspect`) and changes nothing on the host without the owner's word (AGENTS.md). A
workstation without the alias cannot read this host: say so (an audit records the host's logs unexamined) rather than guess an
address.

Every long-lived container on this host logs to the host journal, tagged with its container name, so its log outlives the
container a release recreates or prunes.

| To read | Command |
|---|---|
| one container | `journalctl -t atelier-market-import --since -2d` (market-import prints each round's status as one JSON line) |
| every notice sent or not | `journalctl -u trade-release.service --grep '^Notice '`; the Live control prints its own the same way |
| a kernel out-of-memory kill | `journalctl -k` |
| what the journal holds | `journalctl --disk-usage`, `journalctl --list-boots` |

The journal survives a reboot when it is persistent (Ubuntu's default: `/var/log/journal` exists), bounded by journald's own
cap (by default a tenth of the file system, at most 4 GB). Strategy containers keep Docker's `json-file` log: a Paper run's
seal keeps its runner log's last MiB and its egress log, and Live archives each container's log in its root when the run ends.

## Pausing releases

Stop the timer and let a running tick finish: `sudo systemctl stop trade-release.timer`, then repeat
`systemctl show -p ActiveState --value trade-release.service` until it says `inactive` or `failed` (a running
oneshot tick shows `activating`). Do not kill a tick. `sudo systemctl start trade-release.timer` resumes releases.

## Rolling back

The release plane only moves forward along `main`, so a rollback is a new commit and a new version, not a reselection. Until
that version is admitted, the host can return to the previous version's kept containers by hand
([below](#returning-to-the-previous-version-by-hand)).

1. Name what runs: the IDE's About (version and commit), or the Web container in
   `/var/lib/trade-release/router/active.json` (`trade-release-web-<commit>`).
2. [Pause releases](#pausing-releases) while you work.
3. Revert the bad merge on a branch (`git revert -m 1 <merge-commit>`), or revert back to the last good tag
   ([`CHANGELOG.md`](../../CHANGELOG.md)), merge it through the usual checks and ship that merge commit as a new
   version ([Releasing a version](#releasing-a-version)). Then `sudo systemctl start trade-release.timer`.
4. Check the About dialog names the new commit, and `journalctl -u trade-release.service` shows it routed.

What a rollback does not undo: ledger records and the market directory only grow, and running Paper and Live runs keep the
runtime image and controller they started with. A revision may not read what a later one wrote; a revert that needs the ledger
rewound is a destructive write for the user to decide.

### Returning to the previous version by hand

The host keeps the previous version's containers, and the code already rolls a version back when it finds the journal open with
the Web route on disk not on the candidate (`Release._recover`). To return by hand, put the host in that state and let the next
tick's recovery do the rest: it hands the Paper API to the previous controller, starts the previous Web and Live control and
routes the Web back under the account lock, writes `failed/<revision>` so the version is never selected again, and stops the
bad version's containers. After a data generation cutover the previous controller cannot read the new ledger, so this does not
apply. Below, `NEW` is the bad version's commit and `OLD` the previous one.

1. [Pause releases](#pausing-releases). If `/var/lib/trade-release/transaction.json` exists, a release is still open:
   start the timer, let the control recover it, and pause again.
2. Make sure Live is idle: no run is running or unresolved on the Live page (or in `live status`, [Live on this
   host](#live-on-this-host)). The recovery takes the account lock but does not ask whether Live is idle, and then
   stops the bad version's Live control; the previous control may not read a run a later version prepared. Stop such a run
   from the Live page and wait until it is resolved.
3. Name the two versions. `NEW` is the revision in `/var/lib/trade-release/router/active.json`
   (`trade-release-web-NEW`). `OLD` is the newest other Web container whose revision has no marker in
   `/var/lib/trade-release/failed/`:

   ```sh
   ls /var/lib/trade-release/failed
   docker ps -a --filter name=trade-release-web- --format '{{.CreatedAt}}  {{.Names}}' | sort -r
   ```

4. As root, from the running control's code, write the journal in the format `Release.journal` writes and point the
   Web route on disk back at `OLD` (the loaded route stays on `NEW` until the recovery switches it):

   ```sh
   cd "$(readlink -f /var/lib/trade-release/control/current)"
   python3 - NEW OLD <<'EOF'
   import fcntl, sys
   from deploy.paper_host import PAPER, PaperHost
   from deploy.durable import durable_json
   from deploy.release_host import WEB, Config, DockerHost
   new, old = sys.argv[1:3]
   config = Config.installed()
   web, paper = DockerHost(config), PaperHost(config)
   with (config.state / "lock").open("a") as lock:
       fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)  # as deploy.release main: never beside a tick
       if (config.state / "transaction.json").exists():
           raise SystemExit("transaction.json exists: a release is still open")
       if web.disk_route() != WEB + new or paper.disk_route() != PAPER + new:
           raise SystemExit("the routes do not name NEW")
       web.checked(WEB + old)
       paper.checked(PAPER + old)
       durable_json(config.state / "transaction.json", {"candidate": WEB + new, "previous": WEB + old})
       web.persist_route(WEB + old)
   print("Journal written; start trade-release.timer")
   EOF
   ```

5. Start the timer: `sudo systemctl start trade-release.timer`. The next tick, under the same control, prints
   `Rolling back uncommitted Web release NEW` (the code's word for any open journal), `Paper API on controller OLD`,
   `Restored previous Web release trade-release-web-OLD` and `Recovered a pending release transaction`; the one after
   prints `Nothing to release from deploy-ready (…); keeping trade-release-web-OLD`. Check the About dialog names `OLD`.

If the recovery fails, the journal stays and every tick tries again, with a failure notice each time; read the reason in
`journalctl -u trade-release.service`. Do not delete or edit a journal then: the code does not tell a half-done rollback from a
half-done release, and it keeps the journal for exactly this. Do not delete `failed/NEW` later either: that retries `NEW`.

What it does not move back: the compose services stay on `NEW`'s images and definition; move them by hand as in [Compose
services](#compose-services) with `--revision OLD`. Paper and Live runs started under `NEW` keep running on what they started
with, and `OLD` may not read what `NEW` wrote. `control/current` stays `NEW`'s control, which hands over to the next admitted
version; the fix still ships as a new version, released over `OLD`.

## Execution over SSH

The workstation reaches this host's Paper and Live over SSH, and the host opens no other port for it
([design](../../docs/plans/remote-execution-ssh-20261220.zh.md)). One SSH connection carries one request: the workstation IDE
sends `{"method","path","body"}` as one line, the `trade-exec` account's forced command (`exec-gateway`) hands it to the
execution interface's socket `/var/lib/trade-exec/run/api.sock` (the compose service `exec`), and the answer comes back as one
line. It forwards only `/api/live`, to the committed release's Live control, and `/api/paper`, to the Paper router. The release
reads its health checks through it. Live is read-only there until the host's Live control only executes (below): until then
every Live action answers `EXEC_LIVE_READ_ONLY`, and the Live page behind the sign-in is the only place to act. Nothing is
retried; an answer that did not arrive whole is checked again by its request ID.

The `trade-exec` account has no password, no terminal, no forwarding, no `~/.ssh/rc`, is in neither `docker` nor
`sudo`, cannot write its home, and its keys are in the root-owned `/etc/trade-exec/authorized_keys`, each line
`restrict,command=...`. Install and upgrade this host from your own administration account; the product never holds
that account's key. To install, as root from `/opt/trade-app`:

1. `sh deploy/remote/install-exec.sh`. It makes the account, the `trade-exec-api` group, the socket directory, the
   forced command and `/etc/ssh/sshd_config.d/trade-exec.conf`, checks with `sshd -T` that sshd really applies them to
   `trade-exec`, and reloads sshd. Running it again reinstalls the gateway and the sshd file only.
2. On a host installed before the execution interface was its own service, start it once, after the tick has handed
   release control to the version that has it (`Handed release control from … to …` in
   `journalctl -u trade-release.service`), from that control's definition and on the service image `deploy-ready`
   admits: the ledger may still run an earlier version's image, which has no `ide.py exec`. Until it runs, the compose
   services and a data generation's cutover wait, and the health check after each release fails. Remove the older
   socket-directory variable from `/etc/trade/remote.env` (the changelog names it), if it is there.

   ```sh
   d=/var/lib/trade-release/control/current/deploy
   TRADE_SERVICE_IMAGE=$(python3 -c 'import json, urllib.request; print(json.load(urllib.request.urlopen("https://raw.githubusercontent.com/qOeOp/trade/deploy-ready/release.json"))["service"])') \
     docker compose --env-file /etc/trade/remote.env -f $d/compose.yaml -f $d/remote/compose.yaml \
     -f $d/remote/cd.compose.yaml -f $d/remote/paper-cd.compose.yaml --profile exec up -d --no-deps exec
   ```
3. Register this host on the workstation ([Remote machines](../README.md#remote-machines)): run the one line it gives here. It
   adds the workstation's login key to `/etc/trade-exec/authorized_keys` and prints this host's fingerprint, which goes back
   to the workstation.

Then check, with that key: `ssh -tt`, `ssh ... ls`, `ssh -N -L 1:localhost:1`, `ssh -W localhost:22`, `scp` and `sftp`
all fail to give a shell, a forward or a file; `echo x | ssh ...` answers 400; and
`echo '{"method":"GET","path":"/api/live","body":null}' | ssh ...` answers the Live listing.

### Live that only executes

A host whose Live is run from the workstation keeps no research ledger or market directory for it: the workstation reads each
run's research checks (its source, closing history test, replay evidence and market terms) and Paper reconciliation, and sends
them with the request; this host checks the account (key permissions, funds, one run at a time). Its API keys and the start
passphrase are typed here, never on the workstation (the owner, 2026-12-20: 「在远程主机上输入」). In that order, as root:

1. `sh deploy/remote/install-exec.sh` again: it adds `/var/lib/trade-exec/passphrase` (root's alone) and the commands
   below.
2. `/opt/trade-exec/exec-passphrase`: type the start passphrase (12 characters or more) twice. Only its salted scrypt
   hash is kept; run it again to change it. A Live run's first start names it, and five wrong ones within 15 minutes
   pause starts for 15 minutes (stop still works).
3. `/opt/trade-exec/live-key save --environment live`: type the Binance API key and secret. They go only to the running
   Live control's own command on `docker exec`'s stdin; `live-key remove --environment live --ref <ref>` removes one.
   This control refuses key changes sent over SSH (`LIVE_KEY_ON_HOST`).
4. Set `TRADE_LIVE_EXECUTION_ONLY=1` in `/etc/trade/remote.env`. The next release pairs a new Live control in this mode once
   Live is idle, and only then do Live actions over SSH stop answering `EXEC_LIVE_READ_ONLY`; a running run keeps its control
   until then. From then on this host's Web page can no longer prepare a run or change a key.

Then choose this host on the workstation's Live page. A run goes on across months without the workstation: this
host computes each next month's contract list from Binance's public daily klines, from 12 hours before the month on. While Binance
does not answer, or a contract that could still change the list has yet to trade that day, it tries again every ten minutes and
once more when the month begins; a run with no list for the month opens no new position until it has one.

## Live on this host

How a Live run starts is in [`live/README.md`](../../live/README.md#live-execution). The base Paper overlay mounts no Binance
credential. The ledger's Dolt port stays unpublished. Account-mode changes and order tests need the user's explicit scope; a
successful preflight is not evidence of a completed real trade.

A missing snapshot or mount, another root or a mismatched release refuses preparation, credential use and new connections
before their effects. All keys accepted by this installation share the one run/reconcile custody. A REST-only preflight does
not certify a later start's account state. Saved credentials have private versions under `LIVE_ROOT/credentials/`; a run being
prepared is written under `LIVE_ROOT/staging/` and then moved whole into `LIVE_ROOT/runs/`.

Once an hour from 00:30 UTC the Live control starts a comparison container (2 GiB, one CPU) that replays each run's previous day
on the market directory and keeps a summary in `LIVE_ROOT/runs/<run>/compare.json`
([daily comparison](../../docs/plans/live-continuous-step7b-daily-compare-20261113.zh.md)). Each trading start of a running run
also keeps one replay stage container, all day and with the research replay's memory limit, that stays at the last day's cut
and replays only the next day; its state is under `LIVE_ROOT/compare-held/<run>/`, and it goes when the run ends
([held replay](../../docs/plans/held-replay-daily-compare-20261222.zh.md)). A Live contract outside `TRADE_MARKET_ARGS` is
never covered, so its comparison waits.

The host's Web serves the execution plane only (`ide.py serve --execution-plane`): Paper, Live, the line list and each line's
recommendation. The research graph and every read behind it answer 409 `RESEARCH_ON_WORKSTATION` (the paths:
`ide/research_graph/serve.py` `RESEARCH_READS`), and there is no Market page; both are in the workstation's IDE. Run paper and
Live's launch pick a version from the line list, the recommended one first. The Live pages mark open positions at the run's own
venue's mark price, which the Live control reads every 10 seconds ([`live/prices.py`](../../live/prices.py)).

`live status`, `logs` and `stop` stay on the command line for observation and STOP. Run them as a one-off container of the
admitted service image, named for the currently committed owner revision: read it from
`/var/lib/trade-release/router/active.json` (the route's `@id` after `live-` when present, otherwise the routed Web's revision)
and pass it as `LIVE_REVISION`.

```sh
LIVE_ROOT=/var/lib/trade-release/live-root
python3 -m deploy.images --revision "$LIVE_REVISION" --env /root/live-images.env || exit
. /root/live-images.env
live() {
  docker run --rm --read-only --cap-drop ALL --cap-add DAC_OVERRIDE --security-opt no-new-privileges --user 0:0 \
    --tmpfs /tmp:rw,nosuid,size=1g --env HOME=/tmp --env DOCKER_CONFIG=/tmp/docker-public \
    --env DOCKER_HOST=unix:///var/run/docker.sock --mount type=bind,src=/var/run/docker.sock,dst=/var/run/docker.sock \
    --mount "type=bind,src=$LIVE_ROOT,dst=$LIVE_ROOT" \
    --entrypoint python "$TRADE_SERVICE_IMAGE" -m cli.main live "$@"
}
live status --root "$LIVE_ROOT" --run-id RUN
live stop --root "$LIVE_ROOT" --run-id RUN
```

`status` and `logs` are pure observations: they do not release custody, archive logs or recycle containers.

The release holds the private `account.lock` read-only over the `live release-inspect` call and the transaction and route
writes: the systemd service must see the same regular-file inode as the Live control, on a filesystem with local
read-only-fd exclusive flock.

### Backing up the Live root

`LIVE_ROOT` holds what nothing else can give back: each run's inputs, journal, account snapshots, native cache and
logs, and the account slot. Back it up after every run and before host maintenance, when `live status` shows no run
`running` and no other Live command or credential change is in progress (runners write without the root's lock).
Keep the archive private and off this host. It holds account balances and credential paths; when credentials were
saved through the Live page, it also includes their API keys and secrets under `credentials/`, and a saved Telegram
bot token under `notify/`. These files and the archive are not encrypted by the product.

```sh
umask 077
tar -C / -czf "/root/live-root-$(date -u +%Y%m%dT%H%M%SZ).tgz" "${LIVE_ROOT#/}"
```

To restore, stop the release timer and let any release service finish (the next release creates an absent root),
extract into an absent `LIVE_ROOT` at the **same absolute path** (`tar -C / -xpzf ARCHIVE`), preserving private
permissions, the root owner and the saved credential versions and metadata, start the timer, then
`live status` each run. Docker resource names come from the root's path, so a root restored elsewhere cannot find an
unresolved run's network or runner. A run that was unresolved stays unresolved and keeps the slot; settle it as in
[Unresolved Live runs](../../live/README.md#unresolved-live-runs).

## A host installed before 0.10

Its services are compose project `trade-ide`, and a control of 0.10 or later names them `atelier`
([`names.py`](../names.py)), so it would find neither the ledger nor its volume. Every tick of such a control is refused
before it changes anything, with one Telegram notice; the routed version goes on serving, and no release reaches the
host. A release that was interrupted right before is not recovered either. To end the runs below then, `docker start`
the ledger (`trade-ide-ledger-1`) and Paper's way to Docker (`trade-ide-docker-api-1`) if stopped, then the Web and the Paper controller that
`/var/lib/trade-release/router/active.json` and `/var/lib/trade-release/paper-router/active.json` name, then `docker
restart trade-ide-ide-router-1 trade-ide-paper-router-1`, which loads those routes again. Where a data generation cutover
had already removed the ledger's container, make none again: its Paper runs were sealed, and what it held is in
`$TRADE_DATA/archive/` or, before that step, still in its volume. Notices about its `trade-ide` containers (health, memory, restarts, Paper's backup) stop too, and nothing but Docker's
restart policy starts a stopped Live control again, so do not leave it so for long. An open Live run goes on, and a
workstation of 0.10 still lists and stops it. There is no move in place: [install a new host](#installing-a-host), whose ledger mirror fetches `main`, and point
the domain to it. End the old host's Live and Paper runs in the IDE first and
[back up its Live root](#backing-up-the-live-root); its Paper database and run directories stay in its `TRADE_DATA`.

## Release control code

The host executes only the release control code inside the CI-built, digest-pinned service image that `deploy-ready` names. It
never runs deployment code from a fetched checkout or from `main`, and no one installs control code by hand.

`trade-release.service` starts the fixed launcher `/opt/trade-release/trade-release-tick`, which runs the tick in
`/var/lib/trade-release/control/current`, a symlink to `control/<revision>`. When the admitted revision is newer than the
running control's, a tick first **hands over**, before it prepares the host or recovers anything (`deploy/control.py`): it
checks the admitted service image, copies the deployment files out of it, checks that they import with the host's `python3`,
repoints `current` in one rename, prints `Handed release control from … to …` and exits with status 3. The launcher then runs
the tick once more under the new control, never a third time.

- A handoff touches no route and no release container. A refused one (an image that differs from admission, a control that does
  not import) leaves `current` where it was and fails the tick. A version later marked failed keeps its control, which hands the
  next admitted version over.
- A tick that does not hand over recovers a pending transaction, whichever control wrote it, and ends there. A journal not in
  this control's own format fails every tick (`pending journal not in this control's format`) and stays, with the routes and
  containers, for the operator; nothing is guessed.
- Every next version passes through `deploy/control.py`: keep it small and its contract stable (`deploy.release` and
  `deploy.control` importable with the host's `python3`, exit status 3).
- The bootstrap copy in `/opt/trade-release` has no revision: it recovers nothing and only hands over; with no admitted version
  to hand over to, it refuses a pending transaction.

A version that changes the launcher, the units or the timer needs them reinstalled, since the release service cannot write
`/opt` or `/etc`; once that version is routed a notice names each file that differs. [Pause releases](#pausing-releases),
update `/opt/trade-app` to its tag (`git fetch --tags && git checkout vX.Y.Z`) and run
`sudo sh deploy/remote/install-release.sh control` from it. It refuses while the timer or a tick runs; otherwise it installs
them and the bootstrap copy, reloads systemd and starts the timer.

### An earlier version's Paper journal

Earlier controls kept a second journal, `/var/lib/trade-release/paper-transaction.json`, for the Paper controller alone. This
control does not read it, so a tick that finds one stops before any recovery and says so. Hand the Paper API to the controller
of the Web's revision on disk, then remove the file; the release journal, if one is open, is recovered by the next tick as
usual.

1. [Pause releases](#pausing-releases).
2. As root, from the running control's code:

   ```sh
   cd "$(readlink -f /var/lib/trade-release/control/current)"
   python3 - <<'EOF'
   import fcntl
   from deploy.paper_host import PAPER, PaperHost
   from deploy.paper_release import PaperRelease
   from deploy.durable import sync_directory
   from deploy.release_host import Config, DockerHost, read_journal, revision
   config = Config.installed()
   web, paper = DockerHost(config), PaperHost(config)
   with (config.state / "lock").open("a") as lock:
       fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)  # as deploy.release main: never beside a tick
       pair = read_journal(config.state / "paper-transaction.json", frozenset({"candidate", "previous"}))
       paper.known({pair["candidate"], pair["previous"]})  # both Paper routes name a controller of the journal
       controller = PAPER + revision(web.disk_route())
       if controller not in pair.values():
           raise SystemExit(f"the Web's revision has no controller in the journal: {pair}")
       paper.start(controller)
       paper.warm_controller(controller, paper.protected())
       PaperRelease(paper, None).switch(controller)  # under the lifecycle barrier, when another one serves
       paper.normalize()  # ends a write barrier the earlier release left
       (config.state / "paper-transaction.json").unlink()
       sync_directory(config.state)
   print(f"Paper API on {controller}; start trade-release.timer")
   EOF
   ```

   It stops before changing anything when either Paper route names a controller outside the journal's pair, or the
   Web's revision is neither of them; read the routes in `/var/lib/trade-release/paper-router/` and ask before going
   on.
3. Start the timer: `sudo systemctl start trade-release.timer`.

### When the running control fails before it hands over

A control whose preparation or recovery fails still hands over to the next admitted version, and that version's control
recovers whatever is pending: nothing below is needed then. Only a control that fails before or inside `handoff()` (reading the
env file, importing, reading `deploy-ready`, the handoff itself) fails every tick before it can hand over, so it never installs
the version that fixes it. This is the operator's way out; it changes no code and no recovery rule.

1. [Pause releases](#pausing-releases).
2. Look for a pending transaction: `ls -l /var/lib/trade-release/transaction.json
   /var/lib/trade-release/paper-transaction.json` (a leftover `*.pending` file is an unfinished write, not a journal). Do not
   delete, edit or move a journal. With one pending, point `current` only at a control that hands over before it recovers (any
   version after 0.4.0). A control of 0.4.0 or earlier recovers first with its own code; with a journal pending, keep the timer
   stopped rather than point `current` at one.
3. Wait until `deploy-ready` admits a version whose control is fixed: its `release.json` names that version's commit
   with a non-null `image` (`git fetch origin deploy-ready && git show origin/deploy-ready:release.json` in any
   checkout). Until then, every control hands over to the defective one again.
4. Find the previous control: `ls -lt /var/lib/trade-release/control`. The newest directory other than the one `current` names
   is the previous control; it ran ticks without this failure.
5. Point `current` at it, a relative link swapped in by one rename:

   ```sh
   cd /var/lib/trade-release/control
   ln -s <previous-revision> current.new
   mv -T current.new current
   sync
   ```

   If no previous directory exists (the defective control was the first one the bootstrap copy handed to), remove
   `current` instead (`rm /var/lib/trade-release/control/current`): the launcher then runs the bootstrap copy in
   `/opt/trade-release`, which only hands over. It is the code `install-release.sh` last installed; one installed from 0.4.0 or
   earlier refuses while a journal is pending.
6. Start the timer: `sudo systemctl start trade-release.timer`. The next tick runs under the control you chose and
   hands over to the fixed version (`Handed release control from … to …`, `journalctl -u trade-release.service`); the
   launcher's second tick recovers a pending transaction or releases the fixed version under its own control.

Routes and containers stay as the defective control left them; the fixed version is released over whichever version is routed.
