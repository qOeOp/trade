# Remote Paper

**Who this is for.** The automatic release below (CD) serves the author's own deployment only. Its source
repository (`qOeOp/trade`), image names (`ghcr.io/qoeop/trade-*`) and `deploy-ready` channel are written into
`deploy/release_host.py` and `.github/scripts/release-ready.cjs` on purpose and are not settings: a host that
installs it follows the author's versions. Another operator runs the base deployment ([`deploy/README.md`](../README.md))
and updates it by hand, or forks the repository and changes those names in the fork.

Design rationale, history and dated decisions once written here: [`docs/plans/deploy-remote-readme-rationale-20261214.zh.md`](../../docs/plans/deploy-remote-readme-rationale-20261214.zh.md).

## How a version reaches the host

The [continuous Web release plane](../../docs/plans/remote-continuous-delivery.zh.md) runs the Web, its Live control and the Paper controller (no research: it stays on the
workstation), and publishes admitted versions without recreating Paper
runs or strategy containers; the long-lived compose services (the ledger mirror, market import, the Docker API proxy,
the routers, OAuth2 Proxy and `edge`) follow each version's definition while no Paper operation is in progress and
Live is idle ([Compose services](#compose-services)). A merge to `main` is not a release: only a version tag
([Releasing a version](#releasing-a-version)) moves this host, and each version is released by its own control code
([Release control code](#release-control-code)). Bootstrap the plane once on a new host with
`sh deploy/remote/install-release.sh`, after the whole-project `up` below (step 6). It hands control to the newest
admitted version, whose control creates the first Paper controller, Live control and Web, starts the internal Web and
Paper routers that OAuth2 Proxy forwards to, waits until the first release is ready behind the OAuth
allowlist, then enables `trade-release.timer`. Each release reloads the internal proxy once, onto its Web.

`release-ready` in GitHub Actions checks the same source's push workflows (except `docs-pages`) and third-party
checks, downloads the native tested digest artifact for that run/attempt, and appends
`{revision,image,service,runtime}`, the exact tested IDE, service and runtime digests, to two operational branches:
`main-ready` for every `main` build (staging; no host reads it), and `deploy-ready`, which this host reads, only for
the commit of the highest version tag that `main` contains. `deploy-ready` never moves back to an older version, and a
newer untagged `main` build never touches it. A runtime carries forward only when its complete build inputs match the
service source and its source still has successful CI and a retained tested artifact. Each candidate resolves that
qualification afresh; without a match, a null image withholds admission. See the [runtime pairing
contract](../../docs/plans/runtime-release-pairing.zh.md) for input coverage, retained artifact expiry and the
installed-controller update. The host polls this public Git channel every two minutes and does not need a new key or
token. The Web is replaced in place: the release stops the routed Web, starts the candidate and routes to it, so the
remote pages are out until it answers (seconds to minutes). A candidate draws no research graph to warm: it must
answer its line list (`/api/lines`, what its version picker lists) and its service health, and the protected
containers must be unchanged at commit. Nothing probes the public sign-in or watches Paper data advance after the
switch (ceremony audit D1, the owner's 「就地重启发布」 of 2026-12-16).

The [Paper release](../../docs/plans/paper-continuous-delivery.zh.md) publishes the admitted service and runtime
digests inside the Web release of the same version: a version moves Web, Live control and the Paper controller
together, or none of them, under one journal (`transaction.json`). The candidate controller warms beside the routed
one, unrouted; the Web route is the commit, and the Paper API moves to the candidate in one route change right after
it, under the same Live account lock. A failure before the Web commit stops the candidate controller, rolls the Web
back and marks the version failed; an interruption after it finishes the Paper switch on recovery. Existing runner/egress containers, checkpoint originals and image_ref stay unchanged. 0.x
keeps no compatibility between versions: a new controller does not read or migrate a run an earlier version left in
another format; it stays on disk.

The release plane reads these host paths; the install steps below make the first two:

| Path | What it is | Made by |
|---|---|---|
| `/etc/trade/remote.env` | the deployment settings (`env.example`), read by every compose command | the operator, before installing |
| `/opt/trade-app` | a checkout from which the operator installs the release plane (steps 3 to 6 below) and reinstalls its launcher, unit and timer; the release never reads it | the operator, before installing |
| `/opt/trade-release` | the launcher `trade-release-tick` and the bootstrap copy of `deploy/*.py` | `install-release.sh` |
| `/var/lib/trade-release` | release state, including `router/active.json`, and each control's code and compose definition under `control/` | `install-release.sh`, then the release control |

The host runs only the release control code inside the service image `deploy-ready` names
([Release control code](#release-control-code)). Release handoffs can renew only a positively
identified pre-forward same-origin nonce rejection, preserving the original operation ID.

Use `systemctl list-timers trade-release.timer` and `journalctl -u trade-release.service` for publication status. A
failed/interrupted target stays blocked in `/var/lib/trade-release/failed/`, so the timer never loops on it; to retry
it after fixing the cause, delete its marker, and the next tick removes the stopped candidate containers of that
revision before creating them again. A release stopped by the host rather than by the version is undone the same way
but marks nothing: a protected container (the ledger, the Docker API proxy or a Paper runner) that restarted or
changed, host memory below what a candidate needs, a Live run that started during the release, or a version that
starts a new data generation ([below](#a-version-that-starts-a-new-data-generation)). The tick says the version waits
and why, one Telegram notice says the same, and the next tick tries again. A transaction found pending at the start of
a tick (an interrupted release) still marks its version. A pending transaction is recovered before any new selection.
Paper has no journal of its own: a `paper-transaction.json` an earlier version left stops every tick for the
operator ([An earlier version's Paper journal](#an-earlier-versions-paper-journal), ceremony audit D3). After a settled tick the two
newest good containers of each kind (Web, Paper controller, Live controller: the routed version and the previous one)
and the newest failed one stay, older stopped ones are removed, and so are images no container uses, since they can be
pulled again by digest. A failed version older than the routed one can no longer be chosen: its stopped containers go,
and its `failed/` marker goes once none of them remains. The images of a version that waits to be released stay too,
whether or not a container uses them. Running containers, the active routes, runs, ledger records and market inputs
are never pruned. An image this host already holds is checked again but not pulled again. A pull that fails is
tried again after 10, 30 and 60 seconds, all within 800 seconds; when every try failed, the tick fails and its notice
names the image and the kind of reason, and Docker's own words are in `journalctl -u trade-release.service`. A
whole-project `compose up` starts only the ledger, the Docker API proxy, OAuth2 Proxy and `edge`
(its `ide` and `paper` services are workstation-only); it never updates the Web or Paper. The release control code
changes only with an admitted version ([Release control code](#release-control-code)).

### Withdrawing a version

Starting the `release` workflow with a version and `withdraw` ([the release list](../release-list.md)) also keeps this
host off that version: `release-ready` reads the list at every decision and appends an empty record for a withdrawn
newest version, so no later build of `main` admits it again.

- A host that has not switched to it never does, a release of it still being prepared stops before its commit, and
  the host stays on its version until a later one is admitted. It does not go to an earlier version by itself.
- A host already running it keeps running it: nothing is stopped or moved back, and Paper and Live go on. While the
  record is empty a tick no longer recreates compose services that differ from the version's definition. The next
  admitted version replaces it; to leave it sooner, [return to the previous version by
  hand](#returning-to-the-previous-version-by-hand).
- Withdrawing a version older than the newest one changes nothing here.

When the release list cannot be read, `release-ready` fails and `deploy-ready` stays as it is; its next run decides.

### Releasing a version

To release a version, start the `release` workflow with it (Actions, release, Run workflow, or
`gh workflow run release.yml -f version=X.Y.Z`); starting it is the owner's release decision, and everything after is
automatic. The version must be above the newest released one. The workflow opens the bump pull request, which raises
the version in `pyproject.toml`, follows it in `uv.lock` and runs `python .github/scripts/changelog-release.py X.Y.Z`
(every `changelog.d/` entry moves under the version with today's date, breaking entries first, and the files are
deleted; when `pyproject.toml` already carries the version, the entries join its section), and sets it to merge once
its checks pass. It then waits until `main-ready` admits the commit carrying that version, or until that commit's
push runs have ended and its checks and tested artifacts admit it as `main-ready` would, and creates the GitHub
release `vX.Y.Z` on it, with the version's section as notes, which creates the tag. A version may follow another on
the same day. The bump pull request needs the
`RELEASE_TOKEN` secret ([`release.yml`](../../.github/workflows/release.yml) says why and which token). After the
release, the workflow appends the version to the [release list](../release-list.md) in `qOeOp/atelier`, with the
`ATELIER_DEPLOY_KEY` secret; a release does not start without both.

A version's line is `v0.<minor>` before 1.0 and `v<major>` from 1.0; the line is raised exactly when the previous
version's ledger can no longer be used, and patch versions share their line. A version of a new line starts a new
data generation, even when its schema did not change: each deployment archives its ledger and starts the line's new
ledger, published as `main` of the one research repository after the old line's ledger is kept there as the branch
of its line's name, when it reaches that version
([`deploy/README.md`](../README.md#updating), [`deploy/remote/README.md`](#a-version-that-starts-a-new-data-generation)).
So a version whose ledger schema generation (`SCHEMA_VERSION` or `PAPER_SCHEMA_VERSION` in `ledger/db.py`) or market
universe rule (`RULE` in `market/universe.py`, which the market directory records) differs from the newest release's
must raise the line: the workflow refuses a patch version that changes either
(`.github/scripts/release-generation.py`). It refuses one, too, whose entries hold a breaking Paper change (a `- Breaking` entry that names Paper): a version of the same line keeps open Paper runs going on their old runtime beside the new controller. Starting the workflow for a new line is also the owner's authority for its
new ledger.

A commit that changes only documentation builds no image and is never admitted, so its tag never reaches the host:
when the version was raised earlier and the bump changes only this file, the workflow releases the newest commit at
or before it that built the product images, which carries the same product.

The workflow then wakes `release-ready`, which admits the version once every check of its commit has passed and records
a GitHub deployment to `production`; the host switches on its next release tick. A version on a commit behind the
one the host runs is ignored. Its images are the digests `deploy-ready` records for it: the IDE, the service and the
execution runtime `trade-runtime:exec-sha-<commit>` ([Image versions](../README.md#image-versions)); going back to
one is [Rolling back](#rolling-back).

### A version that starts a new data generation

`TRADE_RESEARCH_ORIGIN` names one DoltHub repository whose `main` is always the ledger in use; an earlier version
line's ledger (`v0.<minor>` before 1.0, `v<major>` from 1.0; patch versions keep `main`) is kept as the branch of that
line's name, and a ledger's line is the tag `line/<line>` on its first commit
([main](../../docs/plans/main-is-the-ledger-in-use-20261123.zh.md)). The mirror fetches `main` alone, so the env file
stays as it is. A candidate of a later line starts a new data generation on this host, even when its schema did not
change; one of an earlier line and a mirror without a line tag fail the tick. One of the mirror's line that does not
read it waits (a schema change needs a new line; the release workflow never releases one), and so does a mirror that
has not fetched `main` yet; a mirror of any other repository fails the tick. Any other failure fails the tick before
the journal, as a pull does. Nobody moves the host by hand
([design](../../docs/plans/data-generation-in-release-20261123.zh.md)). A workstation makes and publishes the new
line's ledger when its own update reaches the version ([Updating](../README.md#updating)).

The release waits, changing nothing and marking nothing failed, with one Telegram notice ([Notices](#notices)) that
says why, until all of these hold; every tick checks again. While one of the
first two does not hold, only the version's service image is pulled; its other images are pulled, and host memory for
its Paper controller checked, before anything changes:

- `main` of the repository holds a ledger of that version's line and schema generation, and the branch named after the
  mirror's line holds the mirror's head (both read through DoltHub's public API, no credential): until a workstation
  archived the old line and put the new one on `main`;
- the old generation's Paper runs are sealed and no Paper runner container runs, since their containers bind mount the
  run directories the cutover moves. Once the conditions above hold, the tick ends them itself: it asks the routed
  Paper controller to stop every run it has not sealed (the Paper page's Stop: working orders cancelled, positions
  valued at their last mark, then sealed with its journal and runner log into the Paper database the archive keeps),
  with one notice per run naming it, and waits until each is sealed. They cannot resume in the new generation: their
  candidates and records stay in the archived one;
- after Paper's writes are paused and admitted lifecycle operations finished, no Paper operation is in progress;
- Live is idle, asked inside the account lock, which the cutover holds. A Live run is never stopped for it.

Then the tick stops `ledger` and `market-import`, removes the ledger's container, and archives, in a container of the
version's service image with no network, what the ledger service left: the contents of `$TRADE_DATA/dolt` (the `paper`
directory itself stays, emptied: the Paper controller and docker-api bind mount it), `ledgers` and `dolt-backups`,
renamed into `$TRADE_DATA/archive/<UTC time>-<revision>/`, packs the `atelier-dolt-data` volume there as
`trade-dolt-data.tgz` without the research mirror (DoltHub keeps the old line as its branch), so with the Paper
database, and only then removes the volume. The new ledger does not read that Paper database. The next tick starts the
ledger from the version's own compose definition and waits for its health check (the mirror's first start fetches
`main` alone, with no history of the old line, and makes an empty Paper database), starts market import again if it
ran, and checks that the version reads the new ledger. The tick after removes every other archive it named, so only
the previous generation's stays. Each of these ticks pauses Paper's writes while it works, and the tick that archives
holds the same conditions as above. The market directory stays as it is, unless its members were recorded under
another universe rule than the version's or the version's line is the one whose import stores held months differently
(`market/files.py` `REBUILT_LINE`, v0.7; a host that skips that line keeps its market): then the archive takes its
contents but the lock as well, and market import, started even if it was stopped, builds it anew from
`TRADE_MARKET_ARGS`; until it has, Paper refuses windows the market does not cover. The tick after the cutover
releases the version as any other; until then the routed earlier version cannot read the new ledger.

`/var/lib/trade-release/generation.json` records the cutover's step. Every tick takes the next step before it recovers
or releases anything, never archiving twice; a tick that would archive again after a crash or a failure (a full disk,
say) waits for the same Paper and Live conditions first. Once the new ledger runs the journal stays until a version's
Web release commits: until then a failed release rolls back to the earlier version, which cannot read the new ledger.
Watch it with `journalctl -u trade-release.service` (`Starting line`,
`Archived the ledger's data`, `Data generation cutover started`, `Data generation cutover done`) and the notices.

### Compose services

The long-lived compose services follow the version the release committed
([design](../../docs/plans/release-moves-ledger-mirror-20261116.zh.md)): `ledger` (`ledger mirror`) and
`market-import`, which run the service image, the Docker API proxy `docker-api`, the internal routers `ide-router` and
`paper-router`, OAuth2 Proxy (`oauth2`) and `edge`. On the first settled tick after a version commits (never in the
tick that releases it), each one that runs is compared with what that version's own compose definition creates, and
recreated when they differ. The definition is `deploy/compose.yaml`, `deploy/remote/*.yaml`, the `Caddyfile` and
`oauth2-proxy.cfg` as the version's service image carries them, copied into `control/<revision>/deploy/` beside the
code (`/etc/trade/remote.env` is not written). A version's command, mounts, settings and configuration files for these
services therefore arrive with the version, with no operator step, and a service whose definition the version does not
change is left running. So is one whose definition differs only by what the env file changed since, until a version
recreates it. A recreate is `compose up --no-deps --force-recreate`; the ledger must pass its health check within 10
minutes, every other service must still run 30 seconds later.

What each one interrupts: the ledger, a short outage of ledger reads for the Web, Paper controller and Live control
(the Paper database and the research mirror live in `$TRADE_DATA/dolt` and the `atelier-dolt-data` volume and survive
it); `docker-api`, the Paper controller's Docker calls (its run list, starts, stops, resumes and seals refuse with
`RUNTIME_UNAVAILABLE` and its seal loop skips a round), while running runs go on, since their runner and egress
containers are the engine's own and never call the proxy; the routers, the IDE or its Paper API for seconds; `oauth2`
and `edge`, login and HTTPS for seconds. A comparison already running on the Paper page fails and can be started
again.

It waits, and the tick says why, until no Paper operation is in progress and Live is idle: no Paper run is starting,
stopping, or ended or unsealed and so about to be resumed or sealed, and Live answers idle inside the account lock,
which it holds during the moves. Running Paper runs do not hold it back. Paper's writes are paused for the moves, as
in a release, and lifecycle operations already admitted finish first. After the moves the routed Web and the Paper
controller must answer and the public API must still refuse without login, within 3 minutes. A service that is stopped
or absent (market import before step 5 below) is never started.

On any failure each touched service whose image a variable names (`ledger`, `market-import`, `docker-api`) and that
changed image is recreated on the image it ran before, and the tick fails (a Telegram notice as for any failed tick).
A definition cannot be put back (the previous version's may be gone), so a service the move changed only by its
definition stays on it. A service put back is newer than the routed Web: a later tick moves it again under the same
conditions once it is an hour old, as long as it was created within two hours of the routed Web, so a version makes at
most three moves an hour apart. Every tick compares each running compose service with what the routed version's
definition creates, and after the last move a Telegram drift notice names each service left on another image or
definition; it stays until the next version. To move one by hand, name the active version's images (`python3 -m
deploy.images --revision <revision> --env /etc/trade/remote.env`) and run `compose up -d --no-deps <service>`
(`--profile local-research-import` for market import) with the compose files under
`/var/lib/trade-release/control/current/deploy/` (below). An operator's own recreate of a service after a release
counts the same: within those two hours the release moves it again an hour later if it differs from the definition.

Since the env file keeps the image of the host's install, name the routed version's images in it the same way before
any whole-project `compose up`, or compose puts the ledger back on the older image.

### Live control pairing

Every release pairs a Live control with its Web; the operator installs nothing for it. The routed Web uses the control
of its own revision, so every release pairs a new control, one that changes only Web paths included. Each revision
gets `live/<revision>/configuration.json` (a `live-control-v2` snapshot of what the host gives it: the custody root,
the research reader `/var/lib/trade-release/profiles/research.json` each tick writes, the market directory
`$TRADE_DATA/market` mounted read-only for the contract terms, the admitted runtime and its socket) and
`live/<revision>/socket/`. Web mounts only that socket directory read-only and keeps `--live-router=ide-router`; Paper
and the browser never mount the custody root. The control mounts the custody root at the same path and the release
state read-only. It runs as root with every capability dropped but `DAC_READ_SEARCH`. A run's runner and egress
containers and the daily comparison run as the same user. The runner and egress have no capabilities at all and write
only their own root-owned run directories. It is a privileged Docker controller, with the host Docker socket, not a
hostile-code sandbox. It has no TCP listener or frontend-network membership, and a 768 MiB memory cap.

The custody root is `/var/lib/trade-release/live-root` (`LIVE_ROOT` below). A new host's install
(`install-release.sh`) creates it, mode 0700 and owned by root, together with its empty `account.lock` (0600, the
same owner). Once it exists a release only checks it: a root or lock with another owner or mode, a symbolic link or a missing lock is
refused and never repaired or recreated, and the release keeps the current pair. The root never moves.

The candidate, its contracts and leverage are chosen for each run on the Live page, as on the Paper page: the
version selected in the toolbar's Version (below), read from the research ledger's head when the run is prepared and frozen in
it. No strategy file is staged and no API key or secret is written on the host.

A release waits until Live is idle: no run holds account custody and every runner it started is seen. The current
control inspects the account inside the account lock (`live release-inspect`) before anything is prepared, and the
candidate's control again before the journal and at commit. While Live is busy or unresolved, or a read in progress
holds the lock, the current Web/control pair stays, Web-only changes included, and the next tick asks again; an
inspection that fails to run counts as unavailable. A new control does not take over, read or migrate a run an earlier
version prepared (0.x keeps no compatibility, as for Paper above). Such a run stays on disk under `runs/`, and while
its runner container still runs the account counts as unavailable. During a paired update, new effect-producing Live
requests wait for a committed owner; reads and STOP remain available. Existing runners are never restarted for
publication. Once the new route is committed, still inside the account lock under which Live answered idle, the
release stops every other control (`docker stop`, verified by its revision label). A rollback stops the candidate's
control the same way. A stopped control keeps its restart policy, so starting it again restores it. Pairing does not
query a venue, read a key, arm a strategy or change account settings. See the [storage and locking
decision](../../docs/plans/live-web-control.zh.md).

Once the paired release is verified, operators use the **Live** page in the existing authenticated IDE.
Save a credential version, choose the candidate, its contracts and leverage, and prepare its run. **Check account**
makes a read-only venue connection; **Start live** presents the frozen source hash and configuration before
submitting a trading start. Credential inputs clear after submission and saved secrets are never returned
by the page. An active or unresolved run retains its credential version until local custody is resolved.
The same dialog sets up Telegram notifications: create a bot with @BotFather, send it any message, then save
its token. The control binds the one private chat that messaged the bot and keeps both in
`LIVE_ROOT/notify/telegram.json` (0600); it then sends run starts and ends, fills, runs needing attention and a
daily summary at the first check after 00:00 UTC, from the control container to `api.telegram.org` over the backend
network. Each run notice ends with the run's page, `https://<TRADE_DOMAIN>/?live=<run_id>`, which a phone opens as
that run's page. `LIVE_ROOT/notify/state.json` records what was sent, so a restart or a second control does not resend.

The page remains a controller: closing it does not stop a strategy. **Request stop** remains available
while a start response is pending or observations cannot refresh. Wait for native terminal evidence and
account reconciliation; a recorded control request alone does not prove a fill or a flat account. Use
explicit request recovery for an uncertain response instead of submitting another start.

### Notices

The release tick sends to the same chat, from the host, what fails outside Live: a tick that failed (one that timed
out after 75 minutes, was killed, or failed outside its own notices, such as at the lock or the env file, is told by
`trade-release-failed.service`, the unit's `OnFailure=`, once until a tick succeeds; a host that is down or cannot reach
Telegram sends nothing); an admitted
version that waits before its new data generation ([above](#a-version-that-starts-a-new-data-generation)), and each
Paper run its cutover ends; a routed Web
that does not answer, or whose Live control or Paper controller health fails through the router; a
`ledger` or `market-import` container that is unhealthy, whose last exit was out of memory, or that restarted (sent
at 1, 2, 4, ... restarts; not while a cutover's journal is at its archive steps, which stop both, until the tick that
starts them again); a Paper run that stopped and could not resume; and a research ledger whose publish has
failed for 30 minutes or whose origin history changed elsewhere (read through the routed Web; not while the admitted
version, of another line than the routed one, waits for its new data generation, for Live included, since `main` then
holds the new line's ledger and the old line's mirror has no writes of its own to publish); a Paper database whose
backup has failed for 30 minutes (the ledger service's health check prints the delay); and a disk of `TRADE_DATA` or
of the release state with less than 10 GiB free (again only after it was back above 15 GiB). On each tick that
releases nothing it also compares the host with the routed version's admitted record: its Web, Paper
controller and Live control by revision label, image digest and route, and each running compose service by that
version's definition. One notice per version says `vX.Y.Z live: N/N services on <revision>` with the Web revisions
kept for a return by hand, what that tick cleaned and the `failed/` markers, or names each part that differs. Each
is sent once while it lasts and again only after it cleared; `/var/lib/trade-release/notices.json` records what was sent.
While that file cannot be saved (a full disk), one message says so with what is new, and later notices are only in the
tick's log until it can. It reads the token file under `LIVE_ROOT`;
without a saved token nothing is sent.

## Installing a host

This overlay puts the existing IDE and Paper deployment behind Caddy HTTPS and OAuth2 Proxy. Only members of
one GitHub team get in; neither organization membership, an email domain nor the page's CSRF token grants login.
Only ports 80 and 443 are published. Paper, Dolt, OAuth2 Proxy and Docker remain internal.

Use a native Linux **amd64** host: the release plane admits and accepts amd64 images only. It needs Docker Engine with
the Compose plugin 2.28 or newer (`!reset`, `!override`, and `config --environment`, with which the release control
reads `/etc/trade/remote.env`), `python3` 3.12 or newer and `git` (the release control fetches the public channel with
it); no `uv`. Ubuntu 26.04's Docker 29.1, Compose 2.40 and Python 3.14 packages qualify. Every release pairs a Live
control beside its Web. Paper runs are admitted by memory, not by count
([paper-admission-by-memory](../../docs/plans/paper-admission-by-memory.zh.md)), one per source. The controller
derives the room from the host itself ([derived-host-limits](../../docs/plans/derived-host-limits-20261208.zh.md)), so
a larger host needs no setting. `TRADE_PAPER_MEMORY` (a size such as `4g`) in `/etc/trade/remote.env` only caps it
further; leave it empty unless you want that. The release plane passes it to each Paper controller it creates, so a
change applies from the next admitted version's controller. The example's 2 GiB ledger cap is a candidate deployment
budget, not a tested capacity result; do not change an existing deployment's cap without evaluating its load.

1. Choose the server, retain its public IPv4, and point your `TRADE_DOMAIN` to it, and any
   `TRADE_DOMAIN_ALIASES`, which redirect to it. Check inbound HTTPS
   and the container's actual public egress independently. Permit ports 80/443 for ACME and HTTPS;
   do not expose 8765, 8767, 13330 or the Docker API.
2. Register a GitHub OAuth App with homepage `https://<TRADE_DOMAIN>` and callback
   `https://<TRADE_DOMAIN>/oauth2/callback`; it can stay on your own account. Login is by membership of one
   team: make a GitHub organization (a free one is enough) and a team in it, add the people allowed in, and set
   `TRADE_GITHUB_ORG` and `TRADE_GITHUB_TEAM` to the organization's login and the team's slug, and
   `TRADE_GITHUB_CLIENT_ID` to the app's client ID. A new organization
   restricts OAuth App access, and until it approves this app every login is refused: as its owner, open the
   organization's **Settings**, **Third-party Access**, **OAuth app policy**, then **Review** and **Grant access**
   next to the app. People are then added and removed on GitHub with no server change; a removed member's
   session lasts until it expires (`cookie_expire`, 8 hours).
   Use this dedicated OAuth App, not an exchange API key or a GitHub personal access token.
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

   `ledger mirror` bootstraps the public research origin without a DoltHub publishing key and creates a
   separate, empty `paper` execution database (`ledger/paper.sql`); the Paper controller gets that database's
   accounts and the mirror's reader, never the service administrator. `TRADE_RESEARCH_ORIGIN` must name a research ledger already
   published from a workstation ([First start](../README.md#first-start)): the mirror fetches only its `main`, the
   ledger in use. The mirror never publishes.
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
   `/opt/trade-app`; it starts the execution interface the release checks its health through. It stops at the first failure; remove the `trade-release-*` containers and
   the `router` and `paper-router` directories under `/var/lib/trade-release` it left, then run it again. Once it
   has handed over, it recreates OAuth2 Proxy and `edge` from the admitted version's compose definition, so their
   configuration files follow the active control from then on. The release never reads the checkout.

From then on, every compose command names the active control's definition:

```sh
compose() {
  d=/var/lib/trade-release/control/current/deploy
  docker compose --env-file /etc/trade/remote.env -f $d/compose.yaml -f $d/remote/compose.yaml \
    -f $d/remote/cd.compose.yaml -f $d/remote/paper-cd.compose.yaml --profile exec "$@"
}
```

### Login and HTTPS

Caddy manages certificates in its own volumes. Keep those volumes on updates. Web releases never touch this
proxy or OAuth2 Proxy: a version that changes the `Caddyfile`, `oauth2-proxy.cfg` or either service's definition
reaches them on the first settled tick after it commits ([Compose services](#compose-services)). OAuth2 Proxy keeps
encrypted
sessions in secure HttpOnly cookies and does not pass provider tokens or user headers into the IDE.
The GitHub identity session is independent of Paper process lifetime. `/api/…` returns 401 when login
expires; a full page navigation uses GitHub login. After login, the existing same-origin/CSRF checks still
apply to start, stop and resume. Streaming is flushed without an upstream whole-request deadline.

Do not enable skip-auth routes, wildcard GitHub membership or public origin ports. The internal Docker API
proxy checks create bodies, but a controller it serves can still win a symlink race and bind mount a host path
([measured](../../docs/plans/paper-compose-deployment.zh.md)), so that controller remains a trust boundary.
Before exposing a host to untrusted strategy authors, validate a rootless execution host. Team membership does not isolate hostile users
from one another; the team is for trusted operators only.

Acceptance requires: unauthenticated page/API/SSE denial, a GitHub user outside the team denied (a member of the
organization outside the team included), a team member admitted, expired login does not stop runners, source/host/CSRF checks still hold, logs in the host journal, and a native
checkpoint resume using the same run. Config validation alone is not an actual GitHub callback/HTTPS test.

### Research mirror and Paper database

The mirror's controller syncs the configured read-only research mirror from DoltHub at start and every
60 s; no page starts a sync. DoltHub itself trails the writing ledger by up to its
service's 5-minute publish round, unless that host runs `ledger publish`. Fetch is validated at an immutable commit, then
fast-forwarded; errors keep the previously displayed version and show in the sync status.
No browser request can choose an origin or database. Paper captures the selected strategy's exact source
and required parent inputs into its own database before launch; research updates do not replace running
inputs. Stop, native resume and logs use the execution records. No execution writes are pushed to research.

The databases share a Dolt process. The Paper controller sees only what the mirror writes for it (`--controllers`):
the Paper database's writer and reader and the research reader, never the service administrator or a DoltHub key.
Deleting a sealed run uses the Paper writer, which may delete in the Paper database only. This is separation of
business data paths, not containment of a compromised controller. Execution records and native originals need
persistent disk and separate backup; their `isolated` profile prevents DoltHub publication. See
[`remote-paper-data-split.zh.md`](../../docs/plans/remote-paper-data-split.zh.md) for the storage decision, limits and
4-core/8-GB evaluation scope.

## Logs

The owner's workstation reaches this host as `ssh trade-release`, an alias in its `~/.ssh/config` that names the
host, user and key; the address and key stay out of this repository. An Agent there reads with it (`journalctl`,
`systemctl status`, `docker ps`, `docker logs`, `docker inspect`) and changes nothing on the host without the owner's
word (AGENTS.md). A workstation without the alias cannot read this host: say so (an audit records the host's logs
unexamined) rather than guess an address.

Every long-lived container on this host logs to the host journal through Docker's `journald` driver, tagged with
its container name: the release's Web, Paper controller and Live control containers (`deploy/release_host.py`
`contained`), the compose services ledger, market-import and docker-api, and the routers, OAuth2 Proxy and Caddy
(`compose.yaml`, `cd.compose.yaml`, `paper-cd.compose.yaml` here). So a container's log outlives the container: a
release recreates and prunes containers, and the log of one removed is still there. `journalctl -t <container>` reads
one (`journalctl -t atelier-market-import --since -2d`); `docker logs` still reads a running one. market-import
prints each round's status as one JSON line, so its rounds' history is in its log. The release tick prints every
failure notice's text with its UTC time, kind, key and whether Telegram took it (`journalctl -u
trade-release.service --grep '^Notice '`), and the Live control prints each Live notice the same way; the token
never. A kernel out-of-memory kill is in `journalctl -k`.

The journal survives a reboot when it is persistent (Ubuntu's default: `/var/log/journal` exists) and journald's
own size cap bounds it (by default a tenth of the file system, at most 4 GB). `journalctl --disk-usage` and
`journalctl --list-boots` show both. Strategy containers keep Docker's `json-file` log (docker-api admits only that):
a Paper run's seal keeps its runner log's last MiB and its egress log, and Live archives each container's log in its
root when the run ends ([Live on this host](#live-on-this-host)).

## Pausing releases

Stop the timer and let a running tick finish: `sudo systemctl stop trade-release.timer`, then repeat
`systemctl show -p ActiveState --value trade-release.service` until it says `inactive` or `failed` (a running
oneshot tick shows `activating`). Do not kill a tick. `sudo systemctl start trade-release.timer` resumes releases.

## Rolling back

The release plane only moves forward along `main` (CI ignores a version behind the one admitted), so a rollback
is a new commit and a new version, not a reselection. Until that version is admitted, the host can return to the
previous version's kept containers by hand ([below](#returning-to-the-previous-version-by-hand)).

1. Name what runs: the IDE's About (version and commit), or the Web container in
   `/var/lib/trade-release/router/active.json` (`trade-release-web-<commit>`).
2. [Pause releases](#pausing-releases) while you work.
3. Revert the bad merge on a branch (`git revert -m 1 <merge-commit>`), or revert back to the last good tag
   ([`CHANGELOG.md`](../../CHANGELOG.md)), merge it through the usual checks and ship that merge commit as a new
   version (the `release` workflow, [Releasing a version](#releasing-a-version)). Then `sudo systemctl start trade-release.timer`:
   once CI admits that version, the next tick releases it like any other.
4. Check the About dialog names the new commit, and `journalctl -u trade-release.service` shows it routed.

What a rollback does not undo: ledger records and the market directory only grow, and running Paper and Live runs
keep the runtime image and controller they started with. The compose services follow the reverted
version like any other ([Compose services](#compose-services)). 0.x keeps no compatibility between versions, so a revision
may not read what a later one wrote; a revert that needs the ledger rewound is a destructive write for the user to decide.
A target that failed stays in `/var/lib/trade-release/failed/` until a later version is routed, and the two newest
good Web and controller containers stay on the host for inspection.

### Returning to the previous version by hand

A regression that shows only after the release committed would otherwise run until the revert above is tagged and
admitted. The host keeps the previous version's containers (`KEPT_RELEASES`, `Release.prune`), and the code already
rolls a version back when it finds the journal open with the Web route on disk not on the candidate
(`Release._recover`). To return by hand, put the host in that state and let the next tick's recovery do the rest: it
starts and warms the previous Paper controller and hands it the Paper API (`PaperRelease.restore`), starts the previous
Web and Live control, routes the Web back and persists `router/active.json` under the account lock, writes
`failed/<revision>` so `GitSource.choose` never selects the version again, and stops the bad version's containers.
After a data generation cutover the previous controller cannot read the new ledger, so this does not apply.
Below, `NEW` is the bad version's commit and `OLD` the previous one.

1. [Pause releases](#pausing-releases). If `/var/lib/trade-release/transaction.json` exists, a release is still open:
   start the timer, let the control recover it, and pause again.
2. Make sure Live is idle: no run is running or unresolved on the Live page (or in `live status`, [Live on this
   host](#live-on-this-host)). The recovery takes the account lock but does not ask whether Live is idle, and then
   stops the bad version's Live control (`Release.stop_controls`); the previous control may not read a run a later
   version prepared. Stop such a run from the Live page and wait until it is resolved.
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

If the recovery fails, the journal stays and every tick tries again, with a failure notice each time; read the
reason in `journalctl -u trade-release.service`. Do not delete or edit a journal then: the code does not tell a
half-done rollback from a half-done release, and it keeps the journal for exactly this. Do not delete
`failed/NEW` later either: that retries `NEW` (see above).

What it does not move back: the compose services stay on `NEW`'s images and definition, since they follow
only the admitted version and only while it is the routed one (`Release.follow`); move them by hand as in [Compose
services](#compose-services) with `--revision OLD`. Paper and Live runs started under
`NEW` keep running on what they started with, and `OLD` may not read what `NEW` wrote. `control/current` stays
`NEW`'s control, which ran the recovery and hands over to the next admitted version; the fix still ships as a new
version, as above, and `GitSource.choose` releases it over `OLD`.

## Execution over SSH

The workstation reaches this host's Paper and Live over SSH, and the host opens no other port for it
([design](../../docs/plans/remote-execution-ssh-20261220.zh.md)). One SSH connection carries one request: the
workstation IDE sends `{"method","path","body"}` as one line, the `trade-exec` account's forced command
(`exec-gateway`) hands it to the execution interface's socket `/var/lib/trade-exec/run/api.sock`, and the answer comes
back as one line. The socket is served by the compose service `exec`, apart from the Web, and forwards only
`/api/live` and `/api/paper`: to the committed release's Live control, which it finds in the release's route for each
request, and to the Paper router. The release reads its health checks through it, and moves it to each version as it
moves `ledger`. Until the workstation sends a run's research
checks (below), Live is read-only there: every Live action answers `EXEC_LIVE_READ_ONLY`, and the Live page behind
the sign-in stays the only place to act. Nothing is retried; an answer that did not arrive whole is checked again by its request ID.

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
   admits: the ledger may still run an earlier version's image, which has no `ide.py exec`. The release moves it
   from then on. Until it runs, the compose services and a data generation's cutover wait, and the health check
   after each release fails. Remove the older socket-directory variable from `/etc/trade/remote.env` (the changelog
   names it), if it is there.

   ```sh
   d=/var/lib/trade-release/control/current/deploy
   TRADE_SERVICE_IMAGE=$(python3 -c 'import json, urllib.request; print(json.load(urllib.request.urlopen("https://raw.githubusercontent.com/qOeOp/trade/deploy-ready/release.json"))["service"])') \
     docker compose --env-file /etc/trade/remote.env -f $d/compose.yaml -f $d/remote/compose.yaml \
     -f $d/remote/cd.compose.yaml -f $d/remote/paper-cd.compose.yaml --profile exec up -d --no-deps exec
   ```
3. On the workstation, `python3 -m deploy.exec_register --data <TRADE_DATA> --host <this host>`
   ([Remote execution](../README.md#remote-execution)); compare the fingerprint it prints with
   `ssh-keygen -l -E sha256 -f /etc/ssh/ssh_host_ed25519_key.pub` here, and add the line it prints to
   `/etc/trade-exec/authorized_keys`.

Then check, with that key: `ssh -tt`, `ssh ... ls`, `ssh -N -L 1:localhost:1`, `ssh -W localhost:22`, `scp` and `sftp`
all fail to give a shell, a forward or a file; `echo x | ssh ...` answers 400; and
`echo '{"method":"GET","path":"/api/live","body":null}' | ssh ...` answers the Live listing.

### Live that only executes

A host whose Live is run from the workstation keeps no research ledger or market directory for it: the workstation
reads each run's research checks (its source, closing history test, replay evidence and market terms) and Paper
reconciliation, and sends them; this host checks the account (key permissions, funds, one run at a time). Its API keys
and the start passphrase are typed here, never on the workstation (the owner, 2026-12-20: 「在远程主机上输入」). In that
order, as root:

1. `sh deploy/remote/install-exec.sh` again: it adds `/var/lib/trade-exec/passphrase` (root's alone) and the commands
   below.
2. `/opt/trade-exec/exec-passphrase`: type the start passphrase (12 characters or more) twice. Only its salted scrypt
   hash is kept; run it again to change it. A Live run's first start names it, and five wrong ones within 15 minutes
   pause starts for 15 minutes (stop still works).
3. `/opt/trade-exec/live-key save --environment live`: type the Binance API key and secret. They go only to the running
   Live control's own command on `docker exec`'s stdin; `live-key remove --environment live --ref <ref>` removes one.
   This control refuses key changes sent over SSH (`LIVE_KEY_ON_HOST`).
4. Only once the installed version's workstation sends a run's research checks (Live actions over SSH no longer
   answer `EXEC_LIVE_READ_ONLY`), set `TRADE_LIVE_EXECUTION_ONLY=1` in `/etc/trade/remote.env`. The next release pairs a new Live control in this mode once Live is idle; a running run
   keeps its control until then. From then on this host's Web page can no longer prepare a run or change a key.

Then choose this host on the workstation's Live page. Until the workstation sends a run's monthly membership, a run
that crosses a month denies new entries on its contracts, as it does when the market directory lacks the month.

## Live on this host

How a Live run starts is in [`live/README.md`](../../live/README.md#live-execution). The base Paper
overlay mounts no Binance credential. The ledger's Dolt port stays unpublished. Account-mode changes and order tests
need the user's explicit scope; a successful preflight is not evidence of a completed real trade.

`/var/lib/trade-release/live-root` is the only Live root. A missing snapshot or mount, another root or a mismatched
release refuses preparation, credential use and new connections before their effects. All keys accepted by this
installation share the original durable run/reconcile custody. REST-only preflights retain their existing overlap behavior and do not certify a later
start's account state.

Once an hour from 00:30 UTC the Live control starts a comparison container of its own image (2 GiB, one CPU,
removed when it exits) that replays each run's previous day on the market directory and keeps a summary in
`LIVE_ROOT/runs/<run>/compare.json`; its replay stages have the research replay's memory limit and work in
`LIVE_ROOT/compare-tmp/` ([daily comparison](../../docs/plans/live-continuous-step7b-daily-compare-20261113.zh.md)).
Each trading start of a running run keeps one replay stage container that stays at the last day's cut and replays only
the next day ([held replay](../../docs/plans/held-replay-daily-compare-20261222.zh.md)): it runs all day, with that
stage's memory limit, its state under `LIVE_ROOT/compare-held/<run>/`, and goes when the run ends.
A Live contract outside `TRADE_MARKET_ARGS` is never covered, so its comparison waits.

The host's Web serves the execution plane only (`ide.py serve --execution-plane`): Paper, Live, the line list and each
line's recommendation. The research graph and every read behind it (`/api/view`, `/api/events`, `/api/history`,
`/api/trial`, `/api/comparison`, `/api/state`, `/api/testing`, `/api/bars`) answer 409
`RESEARCH_ON_WORKSTATION`; research is read in the workstation's IDE. The page opens on Runs, and its toolbar's
**Version** lists each open line's versions, the recommended one first, for Run paper and Live's launch; a phone has no
Research tab and picks the same way in Run paper…. Live's launch shows a recommended version's research reading from
the line list, and none for another version.

It also runs without the Market overview (the image's entrypoint does not start it beside `--execution-plane`): the Market page and the phone's Market tab
are on the workstation's IDE only. The Live pages mark the positions of a run not yet ended at its own venue's mark price, which
the Live control reads from Binance's public `premiumIndex` every 10 seconds while its listing is read and
serves in `/api/live`; a run's chart reads its venue's one-minute klines through it as well
([`live/prices.py`](../../live/prices.py)).

The release state holds that fixed private root (`LIVE_ROOT`), outside `TRADE_DATA`, the Paper directories and Git.
Saved credentials have private versions under `LIVE_ROOT/credentials/`; a run being prepared is written under
`LIVE_ROOT/staging/` and then moved whole into `LIVE_ROOT/runs/`.

`live status`, `logs` and `stop` stay on the command line for observation and STOP; they read the root and its containers. Run
them as a one-off container of the admitted service image, named for the currently committed owner revision: read
it from `/var/lib/trade-release/router/active.json` (the route's `@id` after `live-` when present, otherwise the
routed Web's revision) and pass it as `LIVE_REVISION`. `deploy.images` verifies its admitted digests and OCI build
provenance.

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
The current paired controller owns host maintenance.

The release host holds the original private `account.lock` read-only over the service-image `live release-inspect`
call and the transaction and route writes. The systemd service must open that file read-only, see the same
regular-file inode as the Live control, and use a filesystem with local read-only-fd exclusive flock. The release
creates the custody root and its lock together, once ([Live control pairing](#live-control-pairing)); it never
recreates a missing `account.lock` in an existing root or changes its permissions.

### Backing up the Live root

`LIVE_ROOT` holds what nothing else can give back: each run's inputs, journal, account snapshots, native cache and
logs, and the account slot. Back it up after every run and before host maintenance, when `live status` shows no run
`running` and no other Live command or credential change is in progress (runners write without the root's lock).
Keep the archive private and off this host. It holds account balances and credential paths; when credentials were
saved through the Live page, it also includes their API keys and secrets under `credentials/`, and a saved Telegram
bot token under `notify/`. These files and the
archive are not encrypted by the product.

```sh
umask 077
tar -C / -czf "/root/live-root-$(date -u +%Y%m%dT%H%M%SZ).tgz" "${LIVE_ROOT#/}"
```

To restore, stop the release timer and let any release service finish (the next release creates an absent root),
extract into an absent `LIVE_ROOT` at the **same absolute path** (`tar -C / -xpzf ARCHIVE`), preserving private
permissions, the root owner and the saved credential versions and metadata, start the timer, then
`live status` each run. Docker resource names come from the root's path, so a
root restored elsewhere cannot find an unresolved run's network or runner. A run that was unresolved stays
unresolved and keeps the slot; settle it as in [Unresolved Live runs](../../live/README.md#unresolved-live-runs).

## A host installed before 0.10

Its services are compose project `trade-ide`, and a control of 0.10 or later names them `atelier`
([`names.py`](../names.py)), so it would find neither the ledger nor its volume. Every tick of such a control is refused
before it changes anything, with one Telegram notice; the routed version goes on serving, and no release reaches the
host. A release that was interrupted right before is not recovered either. To end the runs below then, `docker start`
the ledger (`trade-ide-ledger-1`) and Paper's way to Docker (`trade-ide-docker-api-1`) if stopped, then the Web and the Paper controller that
`/var/lib/trade-release/router/active.json` and `/var/lib/trade-release/paper-router/active.json` name, then `docker
restart trade-ide-ide-router-1 trade-ide-paper-router-1`, which loads those routes again. Where a data generation cutover
had already removed the ledger's container, make none again: its Paper runs were sealed, and what it held is in
`$TRADE_DATA/archive/` or, before that step, still in its volume. Notices about its `trade-ide` containers (health, memory, restarts, Paper's backup) stop too, so do not leave it
so for long. There is no move in place: [install a new host](#installing-a-host), whose ledger mirror fetches `main`, and point
the domain to it. End the old host's Live and Paper runs in the IDE first and
[back up its Live root](#backing-up-the-live-root); its Paper database and run directories stay in its `TRADE_DATA`.

## Release control code

The host executes only the release control code inside the CI-built, digest-pinned service image that `deploy-ready`
names, which only a version tag moves. The host never runs deployment code from a fetched checkout or from `main`, and
no one installs control code by hand.

`trade-release.service` starts the fixed launcher `/opt/trade-release/trade-release-tick`. It runs the tick (`python3
-m deploy.release tick`) in `/var/lib/trade-release/control/current`, a symlink to `control/<revision>`, the directory
whose name is the running control's revision. When the admitted `deploy-ready` revision is newer than the running
control's, a tick first hands over, before it prepares the host or recovers anything:

1. it pulls the admitted service image by digest and checks it as for a release (this repository, that revision,
   amd64, the admitted digest);
2. it copies `/opt/trade/deploy/*.py` out of a container it creates and never starts, then removes the container;
3. it stages the files in `control/<revision>.new/deploy/`, syncs them, checks that `deploy.release` and
   `deploy.control` import with the host's `python3`, renames the directory to `control/<revision>` and atomically
   repoints `current`;
4. it removes older control directories, keeping the new one, the one that handed over and any a container still
   bind mounts a file from (edge's Caddyfile and OAuth2 Proxy's settings come from the version that last moved them), prints
   `Handed release control from … to …` and exits with status 3.

The launcher then runs the tick once more under the new control, which releases its own version; it never runs a
third. A tick that does not hand over recovers a pending Web or Paper transaction, whichever control wrote it, and
ends there. A newer control reads an older one's journal only when it has exactly the shape the newer control writes
(`deploy/release_host.py` `read_journal`): until 1.0 no version reads another's format, so a journal it did not write
fails every tick as `pending journal not in this control's format` and stays, with the routes and containers, for the
operator; nothing is guessed. A handoff touches no route and no release container. A refused handoff (an image that
differs from admission, a control that does not import) leaves `current` where it was, fails the tick and is noticed
like any release failure. A version later marked failed keeps its control, and that control hands the next admitted
version over. `deploy/control.py` is the handoff every next version passes through: keep it small and its contract
stable (`deploy.release` and `deploy.control` importable with the host's `python3`, exit status 3).

`install-release.sh` installs the launcher, the unit and timer and a bootstrap copy of `deploy/*.py` in
`/opt/trade-release`. The bootstrap copy has no revision: it recovers nothing and only hands over
to the admitted version, whose control then recovers a pending transaction; with no admitted version to hand over to,
it refuses one. On a new host
the installer runs that handoff itself (`python3 -m deploy.release handoff`) before the first release.

A version that changes the launcher, the units or the timer needs them reinstalled: the release service cannot write
`/opt` or `/etc`, so once that version is routed a Telegram notice names each installed file that differs from the
version's own copy ([Notices](#notices)). [Pause releases](#pausing-releases). Once `deploy-ready` admits that version, update `/opt/trade-app`
to its tag (`git fetch --tags && git checkout vX.Y.Z`) and run `sudo sh deploy/remote/install-release.sh control`
from it. It refuses while the timer or a tick runs; otherwise it installs them and the bootstrap copy, reloads
systemd and starts the timer.

### An earlier version's Paper journal

Controls before ceremony audit D3 kept a second journal, `/var/lib/trade-release/paper-transaction.json`, for the
Paper controller alone. This control does not read it, so a tick that finds one stops before any recovery and says
so. Hand the Paper API to the controller of the Web's revision on disk, then remove the file; the release journal, if
one is open, is recovered by the next tick as usual.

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

A tick runs, in order, `Config.installed()` (`deploy/release.py` `main`), then `Release.tick`: `handoff()` first, and
only when it does not hand over `WebHost.prepare()` and `recover()` (the release journal). A control
whose preparation or recovery fails therefore still hands over to the next admitted version, and that version's
control recovers whatever is pending (in its own journal format only, see above): nothing below is needed then. Only a
control that fails before or inside `handoff()` (reading the env file, importing, reading `deploy-ready`, the handoff
itself) fails every tick before it can hand over, so it never installs the version that fixes it. This is the
operator's way out; it changes no code and no recovery rule.

1. [Pause releases](#pausing-releases).
2. Look for a pending transaction: `ls -l /var/lib/trade-release/transaction.json
   /var/lib/trade-release/paper-transaction.json` (`Release.transaction`; the second is an earlier version's Paper
   journal, see above; a leftover `*.pending` file is an unfinished write, not a journal). Do not delete, edit or move a journal. With one pending,
   point `current` only at a control that hands over before it recovers (any version after 0.4.0): it hands over to
   the fixed version, whose control recovers the journal. A control of 0.4.0 or earlier recovers first with its own
   code; with a journal pending, keep the timer stopped rather than point `current` at one.
3. Wait until `deploy-ready` admits a version whose control is fixed: its `release.json` names that version's commit
   with a non-null `image` (`git fetch origin deploy-ready && git show origin/deploy-ready:release.json` in any
   checkout). Until then, every control hands over to the defective one again: a tick under the previous control
   installs the admitted (defective) control, exits 3, and the launcher's second tick fails under it.
4. Find the previous control: `ls -lt /var/lib/trade-release/control`. `hand_off` (`deploy/control.py`) keeps
   `current`, the control it installed, the one that handed over and any older one a container still mounts a file
   from, so the newest directory other than the one `current` names is the previous control; it ran ticks without
   this failure.
5. Point `current` at it the way `hand_off` does, a relative link swapped in by one rename:

   ```sh
   cd /var/lib/trade-release/control
   ln -s <previous-revision> current.new
   mv -T current.new current
   sync
   ```

   If no previous directory exists (the defective control was the first one the bootstrap copy handed to), remove
   `current` instead (`rm /var/lib/trade-release/control/current`): the launcher then runs the bootstrap copy in
   `/opt/trade-release`, which only hands over (and recovers nothing). It is the code `install-release.sh` last
   installed, possibly older than the previous control; one installed from 0.4.0 or earlier refuses while a journal
   is pending.
6. Start the timer: `sudo systemctl start trade-release.timer`. The next tick runs under the control you chose and
   hands over to the fixed version (`Handed release control from … to …`, `journalctl -u trade-release.service`); the
   launcher's second tick recovers a pending transaction or releases the fixed version under its own control. That
   handoff removes the defective control's directory.

Routes and containers stay as the defective control left them. If it failed from its first tick, it released nothing
and the routed Web, Live control and Paper controller are still the previous version's; if it released its own
version first, the fixed version is released over that one as usual.
