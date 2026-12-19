# deploy/remote/README.md 移出的段落原文

历史与设计理由，从 deploy/remote/README.md 移出，2026-12-14

deploy/remote/README.md 只保留用法、结构和使用者须知的不变式（2026-12-14 的精简）。下面每一节是精简前（`origin/main` 74073c2c）README 中被删短或整段移出的段落，逐字保留在代码块里，链接按原 README 所在目录相对书写。README 现行文字仍是这些段落中用法与不变式部分的依据；本文件多出的是设计理由、历史、日期决定和内部机制，供追溯用，不是现行规范。

## 1. release-ready in GitHub Actions checks the same source's p…

````markdown
`release-ready` in GitHub Actions checks the same source's push workflows (except `docs-pages`: the
documentation site is not part of a release) and third-party checks, downloads
the native tested digest artifact for that run/attempt, and appends `{revision,image,service,runtime}`, the
exact tested IDE, service and runtime digests, to two operational branches: `main-ready` for every `main`
build (staging; no host reads it), and `deploy-ready`, which this host reads, only for the commit of the highest
version tag that `main` contains. `deploy-ready` never moves back to an older version, and a newer
untagged `main` build never touches it; each admission also records a GitHub deployment to `production`, which
says only that the version was admitted, since the host does not report back. A
runtime carries forward only when its complete build inputs match the service source and its source
still has successful CI and a retained tested artifact. Each candidate resolves that qualification afresh;
without a match, a null image withholds admission. A commit a channel already admitted keeps its recorded
digests while its checks stay green, so its expired artifacts are not read again; a version's commit that
`main-ready` last admitted takes those digests on `deploy-ready`, however long before the tag it was built. The image resolver and Paper controller also check
the actual runtime image revision's inputs before accepting a pair. See the
[runtime pairing contract](../../docs/plans/runtime-release-pairing.zh.md) for input coverage, retained
artifact expiry and the installed-controller update. The host polls this public Git channel every
two minutes, not the Actions API, and does not need a new key or token. A 15-minute CI reconciliation
backs up completion events when third-party checks finish late. Candidates draw no research graph to warm: each
must answer its line list (`/api/lines`, what its version picker lists) and its service health, then pass routed health, authentication, container-identity and data-progress checks.
````

## 2. The [Paper release](../../docs/plans/paper-continuous-delive…

````markdown
The [Paper release](../../docs/plans/paper-continuous-delivery.zh.md) publishes the admitted service and
runtime digests inside the Web release of the same version: a version moves Web, Live control and the Paper
controller together, or none of them. After the Web candidate starts, it warms a read-only controller, pauses new
writes while draining the existing lifecycle lock, then switches the Paper API, so the Web candidate warms and is
observed against the Paper controller of its own version. Only new starts wait until the Web commits; the Paper
commit follows and enables the new fixed runtime default. A failure on either side before the Web commit rolls
back the Paper controller, then the Web, and marks the version failed; a crash after the Web commit finishes the
Paper commit on recovery.
Existing runner/egress containers, checkpoint originals and image_ref stay unchanged. 0.x keeps no compatibility
between versions (the user's decision of 2026-11-14): a new controller does not read or migrate a run an earlier
version left in another format; it stays on disk.
````

## 3. Use systemctl list-timers trade-release.timer and journal…

````markdown
Use `systemctl list-timers trade-release.timer` and `journalctl -u trade-release.service` for publication
status. A failed/interrupted target stays blocked in `/var/lib/trade-release/failed/`, so the
timer never loops on it; to retry it after fixing the cause, delete its marker, and the next tick removes the
stopped candidate containers of that revision before creating them again. A release stopped by the host rather than
by the version is undone the same way but marks nothing: a protected container (the ledger, the Docker API proxy or a
Paper runner) that restarted or changed, host memory below what a candidate needs, a Live run that started during the
release, or a version that starts a new data generation ([below](#a-version-that-starts-a-new-data-generation)). The tick
says the version waits and why, one Telegram notice says the same, and the next tick tries again. A transaction found
pending at the start of a tick (an interrupted release) still marks its version. A pending transaction is recovered before
any new selection. Paper keeps its own recovery journal beside the Web's (one `failed/` marker covers the
version), with starts kept paused until commit so rollback never replaces a newly started account. Unknown independent routing changes stop automatic operations and preserve
the journal for the operator. After a settled tick the two newest good containers of each kind (Web, Paper controller,
Live controller: the routed version and the previous one) and the newest failed one stay, older stopped ones are removed, and so are IDE and service images no container
uses (and old docker-api images), since they can be pulled again by digest. A Live controller also stays while its Web
remains, and its `live/<revision>/` directory goes with it. A runtime image goes when no container uses it, neither a
Paper controller nor a kept Live directory names it, and the registry still serves its digest: a run that needs it
again pulls it by digest. A failed version older than the routed one can no longer be chosen: its stopped containers
go, and its `failed/` marker goes once none of them remains.
The images of a version that waits to be released stay too, whether or not a container uses them.
Running containers, the active routes, runs, ledger records and market inputs are never pruned.
A whole-project `compose up` starts only the ledger, the Docker API proxy, OAuth2 Proxy and `edge` (its `ide` and `paper`
services are workstation-only); it never updates the Web or Paper. The release control code changes only with an
admitted version ([Release control code](#release-control-code)).
````

## 4. TRADE_RESEARCH_ORIGIN names one DoltHub repository whose …

````markdown
`TRADE_RESEARCH_ORIGIN` names one DoltHub repository whose `main` is always the ledger in use; an earlier version
line's ledger (`v0.<minor>` before 1.0, `v<major>` from 1.0; patch versions keep `main`) is kept as the branch of
that line's name, and a ledger's line is the tag `line/<line>` on its first commit
([main](../../docs/plans/main-is-the-ledger-in-use-20261123.zh.md)). The mirror fetches `main` alone, so the env file
stays as it is. Before its journal, a release asks, with the candidate's own code, read-only, in containers of its
service image with the Paper controller's profiles: which line it publishes as, where the mirror follows, which
branches it tracks and which line it holds, and whether its `ledger service check` refuses the research mirror or the
Paper database with `SCHEMA_MISMATCH`. A candidate of a later line starts a new data generation on this host, even
when its schema did not change; one of an earlier line and a mirror without a line tag fail
the tick. One of the mirror's line that does not read it waits (a schema change needs a new line; the release workflow
never releases one), and so does a mirror that has not fetched `main` yet; a mirror of any other repository fails the
tick. Any
other failure fails the tick before the journal, as a pull does. Nobody moves the host by hand: the owner starting the
`release` workflow for that version is the authority for its new ledger
([design](../../docs/plans/data-generation-in-release-20261123.zh.md)). A workstation makes and publishes the new
line's ledger when its own update reaches the version ([Updating](../../deploy/README.md#updating)).
````

## 5. - main of the repository holds a ledger of that version's …

````markdown
- `main` of the repository holds a ledger of that version's line and schema generation, and the branch named after
  the mirror's line holds the mirror's head (both read through DoltHub's public API, no credential): until a
  workstation archived the old line and put the new one on `main`;
- the old generation's Paper runs are sealed and no Paper runner container runs, since their containers bind mount
  the run directories the cutover moves. Once the conditions above hold, the tick ends them itself: it asks the routed
  Paper controller to stop every run it has not sealed (the Paper page's Stop: working orders cancelled, positions
  valued at their last mark, then sealed with its journal and runner log into the Paper database the archive keeps),
  with one notice per run naming it, and waits until each is sealed (the owner, 2026-12-01). They cannot resume in the
  new generation: their candidates and records stay in the archived one;
- after Paper's writes are paused and admitted lifecycle operations finished, no Paper operation is in progress;
- Live is idle, asked inside the account lock, which the cutover holds. A Live run is never stopped for it.
````

## 6. Then the tick stops ledger and market-import, removes th…

````markdown
Then the tick stops `ledger` and `market-import`, removes the ledger's container, and archives, in a container of the
version's service image with no network, what the ledger service left: the contents of `$TRADE_DATA/dolt` (the
`paper` directory itself stays, emptied: the Paper controller and docker-api bind mount it), `ledgers` and
`dolt-backups`, renamed into `$TRADE_DATA/archive/<UTC time>-<revision>/` (one file system: a rename, never a copy),
packs the `trade-dolt-data` volume there as `trade-dolt-data.tgz` without the research mirror (DoltHub keeps the old
line as its branch), so with the Paper database, and only then removes the volume. The new ledger does not read that
Paper database. The next tick starts the ledger from the version's own compose definition and waits
for its health check (the mirror's first start fetches `main` alone, with no history of the old line, and makes an
empty Paper database), starts market import again if it ran, and checks that
the version reads the new ledger. The tick after removes every other archive it named, so only the previous
generation's stays. Each of these ticks pauses Paper's writes while it works, and the tick that archives holds the
same conditions as above; one step per tick keeps each tick within the release unit's start timeout. The market
directory stays as it is, unless its members were recorded under another universe rule than the version's (a rule is
raised only with a new line) or the version's line is the one whose import stores held months differently
(`market/files.py` `REBUILT_LINE`, v0.7; a host that skips that line keeps its market): then the archive takes its contents but the lock as well, and market import, started
even if it was stopped, builds it anew from `TRADE_MARKET_ARGS`; until it has, Paper refuses windows the market does not cover. The tick after the cutover releases the version as any other; until
then the routed earlier version cannot read the new ledger.
````

## 7. /var/lib/trade-release/generation.json records the cutover…

````markdown
`/var/lib/trade-release/generation.json` records the cutover's step. Every tick takes the next step before it
recovers or releases anything, never archiving twice; a tick that would archive again after a crash or a failure (a full disk, say) waits
for the same Paper and Live conditions first; with the ledger already stopped, all but Paper's lock and run list,
which it cannot read then and which were clear before it stopped the ledger. Once the new ledger runs the journal stays until a version's Web release
commits: until then a failed release rolls back to the earlier version without waiting for it to answer healthy,
since it cannot read the new ledger. Watch it with `journalctl -u trade-release.service` (`Starting line`,
`Archived the ledger's data`, `Data generation cutover started`, `Data generation cutover done`) and the notices.
````

## 8. The long-lived compose services follow the version the relea…

````markdown
The long-lived compose services follow the version the release committed
([design](../../docs/plans/release-moves-ledger-mirror-20261116.zh.md)): `ledger` (`ledger mirror`) and
`market-import`, which run the service image, the Docker API proxy `docker-api`, the internal routers `ide-router` and
`paper-router`, OAuth2 Proxy (`oauth2`) and `edge`. On the first settled tick after a version commits (never in the
tick that releases it), each one that runs is compared with what that version's own compose definition creates, and
recreated when they differ. The definition is `deploy/compose.yaml`, `deploy/remote/*.yaml`, the `Caddyfile` and
`oauth2-proxy.cfg` as the version's service image carries them; the control copies them out of that image once, as
the handoff copies its code, into `control/<revision>/deploy/` beside the code. The release passes the version's
admitted service digest as `TRADE_SERVICE_IMAGE` and the docker-api digest its `deploy/compose.yaml` pins as
`TRADE_DOCKER_API_IMAGE` in the environment (`/etc/trade/remote.env` is not written), and compares, per service:
the image; compose's own hash of the service's configuration (`docker compose config --hash`, which compose stores
on the container as the `com.docker.compose.config-hash` label: command, environment, mounts, limits, networks,
labels); the host file each file-based config (the `Caddyfile`, `oauth2-proxy.cfg`) is mounted from, which names the
control directory of the version that created it; and the content of each inline config. A version's command,
mounts, settings and configuration files for these services therefore arrive with the version, with no operator step,
and a service whose definition the version does not change is left running. So is one whose definition differs only
by what the env file changed since, until a version recreates it. A recreate is `compose up --no-deps
--force-recreate`; the ledger must pass its health check within 10 minutes, every other service must still run 30
seconds later. The release pulls and checks the service and docker-api digests before (this repository, amd64);
compose pulls an image the definition pins by digest (Caddy, OAuth2 Proxy) when the host lacks it.
````

## 9. What each one interrupts: the ledger, a short outage of ledg…

````markdown
What each one interrupts: the ledger, a short outage of ledger reads for the Web, Paper controller and Live
control (the Paper database and the research mirror live in `$TRADE_DATA/dolt` and the `trade-dolt-data` volume and
survive it); `docker-api`, the Paper controller's Docker calls (its run list, starts, stops, resumes and seals refuse
with `RUNTIME_UNAVAILABLE` and its seal loop skips a round), while running runs go on, since their runner and egress
containers are the engine's own and never call the proxy; the routers, the IDE or its Paper API for seconds;
`oauth2` and `edge`, login and HTTPS for seconds. A comparison already running on the Paper page fails and can be
started again. A version's Paper controller creates runs only with the container options its own proxy's
`docker-api/check.go` admits, which is why docker-api follows the version's pin (the user, 2026-11-16).
````

## 10. It waits, and the tick says why, until no Paper operation is…

````markdown
It waits, and the tick says why, until no Paper operation is in progress and Live is idle: no Paper run is starting,
stopping, or ended or unsealed and so about to be resumed or sealed (the Paper controller does those in the Paper
database, which shares the ledger's Dolt process), and Live answers idle inside the account lock, which it holds
during the moves. Running Paper runs do not hold it back: their runners never reach the ledger, and a run that ends
during the restart is resumed or sealed on the controller's next round without using up a recovery attempt; the
move then waits up to 3 minutes for such a run's recovery failure to clear before the tick's notices read it. Paper's
writes are paused for the moves, as in a release (again after a new `paper-router`, which loads the unpaused route),
and lifecycle operations already admitted finish first. After the moves the routed Web and the Paper controller must
answer and the public API must still refuse without login, within 3 minutes. A service that is stopped or absent
(market import before step 5 below) is never started.
````

## 11. On any failure each touched service whose image a variable n…

````markdown
On any failure each touched service whose image a variable names (`ledger`, `market-import`, `docker-api`) and that
changed image is recreated on the image it ran before, and the tick fails (a Telegram notice as for any failed tick).
A definition cannot be put back (the previous version's may be gone), so a service the move changed only by its
definition stays on it. A service put back is newer than the routed Web: a later tick moves it again under the same
conditions once it is an hour old, as long as it was created within two hours of the routed Web, so a version makes
at most three moves an hour apart. Every tick compares each running compose service with what the routed version's
definition creates, and after the last move a Telegram drift notice names each service left on another image or
definition; it stays until the next version (no state is kept: the containers' creation times
are the count). To move one by hand, name the active version's images (`python3 -m deploy.images --revision
<revision> --env /etc/trade/remote.env`) and run `compose up -d --no-deps <service>` (`--profile
local-research-import` for market import) with the compose files under `/var/lib/trade-release/control/current/deploy/`
(below). An operator's own recreate of a service after a release counts the same: within those two hours the release
moves it again an hour later if it differs from the definition.
````

## 12. Every release pairs a Live control with its Web; the operato…

````markdown
Every release pairs a Live control with its Web; the operator installs nothing for it. The control is created with
the same service revision as its Web image and the same qualified runtime pair as the release record, and the routed
Web uses the control of its own revision, so every release pairs a new control, one that changes only Web paths
included. Each revision gets `live/<revision>/configuration.json` (a `live-control-v2` snapshot of what the host gives
it: the custody root, the research reader `/var/lib/trade-release/profiles/research.json` each tick writes, the
market directory `$TRADE_DATA/market` mounted read-only for the contract terms, the admitted runtime and its socket)
and `live/<revision>/socket/`. Web mounts only that socket directory read-only and keeps `--live-router=ide-router`;
Paper and the browser never mount the custody root. The control mounts the custody root at the same path
and the release state read-only. It runs as root with every capability dropped but `DAC_READ_SEARCH`, which reads
the root-only (0700) release state and the private reader metadata: Docker gives a non-root `--user` none of the
capabilities it adds. A run's runner and egress containers and the daily comparison run as the same user. The
runner and egress have no capabilities at all and write only their own root-owned run directories. It is a privileged Docker controller, with the host Docker socket, not a hostile-code sandbox.
It has no TCP listener or frontend-network membership, and a 768 MiB memory cap.
````

## 13. A release waits until Live is idle: no run holds account cus…

````markdown
A release waits until Live is idle: no run holds account custody and every runner it started is seen. The current control
inspects the account inside the account lock (`live release-inspect`) before anything is prepared, and the
candidate's control again before the journal and at commit; a host with no runs answers idle (one 256 MiB helper
run). While Live is busy or unresolved, or a read in progress holds the lock, the current Web/control pair stays,
Web-only changes included, and the next tick asks again; an inspection that fails to run counts as unavailable. A new
control does not take over, read or migrate a run an earlier version prepared (0.x keeps no compatibility, as for Paper above). Such a run stays on disk under `runs/`, and while its runner container
still runs the account counts as unavailable. During a paired update, new effect-producing Live requests wait for a
committed owner; reads and STOP remain available. Existing runners are never restarted for publication. Once the new
route is committed, still inside the account lock under which Live answered idle, the release stops every other
control (`docker stop`, verified by its revision label): idle means none of them holds a run or an unseen runner.
A rollback stops the candidate's control the same way. A stopped control keeps its restart policy, so starting it
again restores it. Pairing does not query a venue, read a key, arm a strategy or change
account settings. See the [storage and locking decision](../../docs/plans/live-web-control.zh.md).
````

## 14. Use a native Linux **amd64** host: the release plane admits …

````markdown
Use a native Linux **amd64** host: the release plane admits and accepts amd64 images only. It needs Docker
Engine with the Compose plugin 2.28 or newer (`!reset`, `!override`, and `config --environment`, with which
the release control reads `/etc/trade/remote.env`), `python3` 3.12 or newer and `git` (the release control
fetches the public channel with it); no `uv`. Ubuntu 26.04's Docker 29.1, Compose 2.40
and Python 3.14 packages qualify. Every release pairs a Live control beside its Web.
Paper runs are admitted by memory, not by count
([paper-admission-by-memory](../../docs/plans/paper-admission-by-memory.zh.md)), one per source. The controller derives
the room from the host itself ([derived-host-limits](../../docs/plans/derived-host-limits-20261208.zh.md)): its
available memory less a release handoff's headroom, a Live daily comparison while a Live run runs and what running
Paper and Live containers may still grow, so a larger host needs no setting. `TRADE_PAPER_MEMORY` (a size such as `4g`)
in `/etc/trade/remote.env` only caps it further; leave it empty unless you want that. The release plane passes it to each
Paper controller it creates, so a change applies from the next admitted version's controller. The example's 2 GiB ledger cap is a candidate deployment budget,
not a tested capacity result; do not change an existing deployment's cap without evaluating its load.
````

## 15. The databases share a Dolt process to keep the deployment sm…

````markdown
The databases share a Dolt process to keep the deployment small. The Paper controller sees only what the
mirror writes for it (`--controllers`): the Paper database's writer and reader and the research reader, never
the service administrator or a DoltHub key. Deleting a sealed run uses the Paper writer, which may delete in
the Paper database only. This is separation of business data paths, not containment of a compromised
controller. Execution records and native originals need persistent disk and separate backup; their `isolated`
profile prevents DoltHub publication. See
[`remote-paper-data-split.zh.md`](../../docs/plans/remote-paper-data-split.zh.md) for the storage decision,
limits and 4-core/8-GB evaluation scope.
````

## 16. A regression that shows only after the release committed wou…

````markdown
A regression that shows only after the release committed would otherwise run until the revert above is tagged and
admitted. The host keeps the previous version's containers (`KEPT_RELEASES`, `Release.prune`), and the code already
rolls a version back when it finds both journals open with the Web route on the candidate, the state of a crash
just before the Web journal is removed (`Release._recover` after `PaperRelease.recover`; test
`test_a_crash_before_the_web_journal_is_removed_rolls_both_back`). To return by hand, put the host in that state and
let the next tick's recovery do the rest: it routes the previous Web, Live control and Paper controller back with its
own health, authentication and lock checks, persists `router/active.json`, writes `failed/<revision>` so
`GitSource.choose` never selects the version again, and stops the bad version's containers. Below, `NEW` is the bad
version's commit and `OLD` the previous one.
````

## 17. The launcher then runs the tick once more under the new cont…

````markdown
The launcher then runs the tick once more under the new control, which releases its own version; it never runs a
third. A tick that does not hand over recovers a pending Web or Paper transaction, whichever control wrote it, and
ends there. A newer control reads an older one's journal only when it has exactly the shape the newer control writes
(`deploy/release_host.py` `read_journal`): until 1.0 no version reads another's format, so a journal it did not write
fails every tick as `pending journal not in this control's format` and stays, with the routes and containers, for the
operator; nothing is guessed. A handoff touches no route and no release container. A refused handoff (an image that differs from
admission, a control that does not import) leaves `current` where it was, fails the tick and is noticed like any
release failure. A version later marked failed keeps its control, and that control hands the next admitted version
over. `deploy/control.py` is the handoff every next version passes through: keep it small and its contract stable
(`deploy.release` and `deploy.control` importable with the host's `python3`, exit status 3).
````

## 18. ### Upgrading a host to 0.5.0…

````markdown
### Upgrading a host to 0.5.0
````

## 19. Before 0.5.0 the release recreated the ledger, market import…

````markdown
Before 0.5.0 the release recreated the ledger, market import and the Docker API proxy from the checkout
`/opt/trade-app` and the overlays in `/opt/trade-release/deploy/remote/`, and OAuth2 Proxy and `edge` mount their
configuration from that checkout. 0.5.0 needs no step: the 0.4 control hands over to it as to any version, the 0.5.0
control reads its compose definition from its own service image, and on the first settled tick after 0.5.0 is routed
it recreates every compose service that differs from that definition ([Compose services](#compose-services)), OAuth2
Proxy and `edge` included (their configuration files are mounted from the checkout, so they differ): a few seconds
of login and HTTPS outage. 0.5 reads ledger schema generation 2: the first version that starts its data generation
by itself (0.5.2) does so on a host still on generation 1 ([A version that starts a new data
generation](#a-version-that-starts-a-new-data-generation)); 0.5.0 and 0.5.1 only wait for it.
````

## 20. /opt/trade-release/deploy/remote/ may then be removed. Kee…

````markdown
`/opt/trade-release/deploy/remote/` may then be removed. Keep `/opt/trade-app` for a later reinstall of the
launcher, unit or timer (above); the release no longer reads it, so it no longer has to follow the routed version.
````

## 21. The host executes only the release control code inside the C…

````markdown
The host executes only the release control code inside the CI-built, digest-pinned service image that
`deploy-ready` names, which only a version tag moves. That is the trust root that already picks which images run;
on a Live host the service image already mounts the Docker socket. The host never runs deployment code from a
fetched checkout or from `main`, and no one installs control code by hand.
````

## 22. trade-release.service starts the fixed launcher /opt/trad…

````markdown
`trade-release.service` starts the fixed launcher `/opt/trade-release/trade-release-tick`. It runs the tick
(`python3 -m deploy.release tick`) in `/var/lib/trade-release/control/current`, a symlink to `control/<revision>`,
the directory whose name is the running control's revision. When the admitted `deploy-ready` revision is newer than
the running control's, a tick first hands over, before it prepares the host or recovers anything, so a control whose
own preparation or recovery fails cannot keep out the version that fixes it:
````
