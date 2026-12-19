---
name: product-doctor
description: Diagnoses what is wrong or unreasonable in the product and its project - code, results, storage, releases, skills, agents, size - against evidence, challenges design choices nobody questions, and reviews proposed mechanisms or skill rules. Use for focused product diagnosis, for checking a change before it merges, for keeping the evidence of a running research session that its transcript cannot show (attach), or a task calling for an overall product or session audit; ordinary strategy repairs belong to research-round.
---

# Product doctor

Find what is wrong (it does not do what it should) and what is unreasonable (it does, but simpler,
faster, steadier or cheaper was possible). Diagnose only: the result is issues, never a repair.
Research conclusions and experiment choice belong to `research-round`. This skill's text changes only for a defect
its method could not reach, found outside it or by its `self` or `governance` lens.

## Boundaries

- Read the checkout, transcripts, CI and service logs, and commands whose `--help` `writes` line names nothing in
  the active ledger or market. Probes that write use a temporary ledger (`ledger temp`), a temporary market and an IDE of the audit's own; Paper runs, `doctor.py sandbox-up`'s (its containers only; `sandbox-down` removes them), never faked Docker.
  AGENTS.md owns authority and credentials; a diagnosis grants none, picks no candidate and changes
  no target. Outside literature goes through `research-sources`, its keys included. The skill and `doctor.py` run
  as `origin/main` holds them: `scan` and `report` say whether they do (`doctor`).
- A full audit, or focused questions that together cover a session, runs in a fresh session sharing
  no context with the work audited (not the research session, its sub-agents, or one that attached or
  discussed it). Otherwise stop and give the user the steps: end the research session; open a new
  one; hand it transcript paths, ledger commit range, checkout commit, and any attach evidence
  directory and diagnoses, nothing else; invoke this skill. Transcripts: [hosts.md](references/hosts.md).
- Attach keeps the evidence of a running session: [attach.md](references/attach.md).

## Focused diagnosis

One question: steps 3, 4, 6 and 7, then its issues (step 8), no `report`. Examine what answers it and stop.

## Change check

A change before it merges, first in a fresh session given only its base, branch and description. Class it by
[change-classes.md](references/change-classes.md); acceptance short of its class's is a finding. Read what it changes
and every caller of that; list the states the changed code can meet, and exercise those its tests do not and every
other path into the same state. A claim is a `doctor.py probe DIR ID PROBE --tree BRANCH --control-tree BASE` (DIR: the
check's evidence directory): `shown` means the base reads otherwise, so the change made it and it is fixed before the
merge. A reading the base shares predates the change: of the cause the change fixes, it is fixed in the change; of
another, it becomes an issue (step 8). `doctor.py recheck DIR COMMIT --tree BRANCH`, COMMIT the branch squashed onto
BASE, says whether its own tests fail without it. State `doctor.py net DIR BASE --tree BRANCH` and the mechanisms,
branches and tests the change adds and removes. Growth a smaller change avoids is `shown` by that change on a scratch
copy passing the same probes. A fix to a product file in `doctor.py scan --days 28`'s `fixed_files`, or of a cause
shared by findings closed in those days, is one restatement closing its object's open findings, without growing the
file, its test a case of an existing one, unless its description says why none holds; otherwise that is the finding.
Report nothing unproven; stop at the change's reach.

The first check is this full one. Fixes to its findings are checked by a fresh session given only those findings, the
fix diff and the change's base: what the fix changes is checked as above with BASE the checked head, and each finding
is probed again; one reading as it did at the checked head is still the change's, fixed before the merge, not an
issue. The growth stated stays the `net` against the change's base. The full check runs again only when the scope grew
beyond those fixes.

## Themed audit

An overall audit takes one theme; a full one runs when the user names it or before a new version line. Read the
signals: `doctor.py scan` (its help says what), the open findings and CI runs by `gh`, the last two records. Take the theme the user
names, else the first that holds; say why and what is left out:

1. **Stop harm** (`harm`): an open finding that risks money, records or wrong results and is new, changed or not yet
   rechecked; one only waiting for authority or under a claim does not count. Merge by cause, order by reach and cost
   paid, probe on `origin/main`; search for nothing new (no step 2 or 5).
2. **Slim** (`slim`): an object fixed again and again, well ahead of the rest, whose tests outgrow it (`git log --numstat`
   on both), or holding most of `doctor.py slim`'s candidate lines. Net growth only orders (a growing product always has some). Group Shape and **checks**: [slim.md](references/slim.md).
3. **Friction** (`friction`): a wait, repeat or decoding by the user or Agents that grew or that they named. Group Use.
4. **Find** (`find`): otherwise. It stops, saying which, when open findings neither `authority` nor `claimed`
   outnumber twice those closed in the last seven days, or when the last two `find` records confirmed nothing above
   minor and no repair since recurred; the user or a new version line restarts it. Take the object most changed since
   the last record, under the group of [lenses.md](references/lenses.md) `scan` shows it never or longest without, its
   `quiet` and `never_ran` files and `unreached` scenarios read with its changes.

Declare one to three objects and their tests, and those lines of the groups that apply to them (a listed one
as ITEM/SCENARIO where only some do) with `doctor.py scope` before any evidence, harm its objects alone; `report` judges against it. Then the steps below on those alone: step 1's "every line" and step 5 (slimming aside) belong to a full audit.

## Full audit

1. **Pin.** Your first message gives a time and token budget. Every line of [lenses.md](references/lenses.md) and every
   object of `scan` runs, with the second passes, refutations and challenges, whatever it costs; the budget
   limits only what is beyond those, and past 70% none is added. Fetch; judge `origin/main`, not the session's
   checkout: the evidence directory's first row pins its commit for the rest of the audit.
2. **Map and pass.** To `scan`'s objects add what the tree does not hold (`@name`). Nobody has the list: first a fresh
   sub-agent, given the tree, works out what today's product runs, keeps, calls, publishes and
   depends on, each with file and line, and what the bracketed scenarios of `lenses.md` miss or name in vain; a miss is
   run too, and is a finding of this skill. A folded part that is a thing of its own gets its own pass. Pair every line and every object, first
   what changed since the last audit. Give each pass to a fresh sub-agent with one
   perspective and one object, or two whose contract it checks (from what one produces to what the other assumes),
   evidence paths, the audit's one evidence directory, the ITEM and SUBJECTs to `doctor.py run` there, no suspects of
   yours and no cap on findings. It lists the object's modes, tracks and states from the code before it runs any. It
   names what it did not reach with `doctor.py unexamined` and ends when the object's paths are exercised, not at its
   first findings. At most four passes at once, one of them heavy (replay, build); measure costs with nothing else
   running. A script gathers; a sub-agent still judges. Once every line and object has had its pass, each object with
   a `shown` finding not plainly minor (step 6) gets one more down every other path into the same state (cancel,
   market exit, close, warm-up, restart). Suspects of yours still open after the
   passes you probe yourself; no agent is briefed with them.
3. **Probe, then claim.** Record exercises with `doctor.py run` and claims with `doctor.py probe` under the pass's
   item (`--item`), whose control must give the other reading, on `origin/main` as the directory pinned it; a cost takes `doctor.py cost`, a rate, not one time
   (`--help` says the forms; run as `uv run --frozen python .agents/skills/product-doctor/assets/doctor.py`); a scratch
   copy is a commit of a worktree of this repository, its `--tree`. State with contents comes from the tests' builders,
   which a probe imports from its tree: `tests/registration/world.py` and `tests/replay/world.py` (a temporary ledger
   with lines, registrations and run rows; runtime, market and runner stand in), `tests/live/test_runs.py`'s
   `LiveFixture` (Live's run state on a fake host), `tests/live_loopback/` (a venue), `ide/web/scripts/load.mjs` (the
   IDE's modules). What a builder stands in for is not examined; a consumer is fed its producer's real output. Only
   `shown` proves code's behaviour; otherwise say unverified. Findings of use, words or growth (**value**,
   **size**, **delivery**, **agents**, **burden**, **governance**) are claimed from located counts, quotes or a
   removal run and refuted from their sources; those passes judge, not only count. A help call or a script alone is
   not a defect. Evidence names no credential and is never edited: a wrong row is named in the report.
4. **Examined means exercised.** A subject whose real dependency (network, container, browser, host, account) or
   other path was out of reach, also by a temporary container of the product's own image and a read-only public
   source, is *not examined*: a `doctor.py unexamined` row with what stopped it; a mention in the pass's summary is
   not enough. A stand-in, a passing unit test or reading the code does not examine it, unless the lens asks for a
   fake. Any such row makes the audit partial: never `pass`, `clean` or `full`. Exchange behaviour is reachable
   on Binance Demo (`python3 -m deploy.live_demo`), never by its key; the real account and any change to the release
   host are outside every audit.
5. **Challenge quiet choices.** Each full or slimming audit takes several choices that raised no alarm, beside the
   first passes. A fresh sub-agent designs from the need before reading the code; a run on a scratch copy measures
   the difference. Verdict: keep (with the premise whose failure reopens it), change, remove, or cannot tell. The
   `docs/plans/doctor/index.zh.md` list is challenged only when its stated reason fails.
6. **Refute.** After the passes, fresh sub-agents get the recorded claims, step 5's included, at most eight each and those
   of one object together, as object, trigger, expected and observed, without their proof (your own guesses are not
   recorded claims and never go to a refuter), and try to break each: first
   who calls it and whether normal use reaches the trigger; then whether a README, docstring, `docs/plans/` file or
   test states it on purpose (not enough alone against a step 5 claim); then a run of its own (code's behaviour
   through `doctor.py probe --refutes`, a removal or count by `doctor.py run` under the claim's subject). Confirmed, by design (cite where; not when its stated reason no longer
   holds), false, duplicate or undecided; reading alone leaves code's behaviour undecided. Confirmed reaches an
   issue; report its count and the overturned ones. A defect is minor when it takes a hand-damaged file, or a call
   that nothing in the product makes.
7. **Remedy.** In order, saying why each earlier one does not fit: none; restate the mechanism so special cases
   merge; remove; add, only for a wrong output, a trust boundary or recurrence. Net mechanisms, rules and words must
   be stated. An issue calls a code remedy unverified unless it ran on a scratch copy, where the callers, retries
   and documented repairs it touches still worked. A remedy that relaxes a refusal, audit, trust boundary, stored
   record or order safety, their tests, a test bar or a CI gate is an `authority` item: ask the user; adding or
   tightening a refusal, audit, test, test bar or CI gate, or a restatement keeping every outcome, is not.
8. **Report.** Issues per [record.md](references/record.md), updating existing ones. Report `doctor.py report`
   verbatim, spent against budget (time at least its evidence span; tokens the host
   hides are unknown), and the `@` objects no pass took. For an audit of one session, tell the user only of perspectives its
   objects touch; the record keeps the report whole. Absence of findings says only what was tried. Trend claims
   need repairs that held. Rerun what the report calls not exercised or not examined before the temporary ledgers,
   markets and containers go; then, with each probe in its issue, stop the audit's own processes by the PIDs it kept
   (`doctor.py run` stops only what stays in its process group), and remove its copies.
