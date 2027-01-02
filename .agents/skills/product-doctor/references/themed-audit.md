# Themed audit

An overall audit takes one theme. Read the signals: `doctor.py scan` (its help says what), the open findings and CI runs by `gh`, the last two records. Take the theme the user
names, else the first that holds; say why and what is left out:

1. **Stop harm** (`harm`): an open finding that risks money, records or wrong results and is new, changed or not yet
   rechecked; one only waiting for authority or under a claim does not count. Merge by cause, order by reach and cost
   paid, probe on `origin/main`; search for nothing new (no new passes or challenges of quiet choices).
2. **Slim** (`slim`): an object fixed again and again, well ahead of the rest, whose tests outgrow it (`git log --numstat`
   on both), or holding most of `doctor.py slim`'s candidate lines. Net growth only orders (a growing product always has some). Group Shape and **checks**: [slim.md](slim.md).
3. **Architecture** (`architecture`): findings closed since the last record share a cause across objects: each mode
   keeps its own copy of one boundary, or a fault in one part stops another or is hidden by it. Group Shape,
   **consumers** and **gates**, and challenges of quiet and "by design" choices ([audit.md](audit.md)).
4. **Friction** (`friction`): a wait, repeat or decoding by the user or Agents that grew or that they named. Group Use.
5. **Find** (`find`): otherwise. It stops, saying which, when open findings neither `authority` nor `claimed`
   outnumber twice those closed in the last seven days, or when the last two `find` records confirmed nothing above
   minor and no repair since recurred; the user or a new version line restarts it. Take the object most changed since
   the last record, under the group of [lenses.md](lenses.md) `scan` shows it never or longest without, its
   `quiet` and `never_ran` files and `unreached` scenarios read with its changes.

Declare one to three objects and their tests, and those lines of the groups that apply to them (a listed one
as ITEM/SCENARIO where only some do) with `doctor.py scope` before any evidence, harm its objects alone; `report` judges against it.

## Several areas by sessions

When the user wants several areas audited, or the areas chosen and sessions sent out for them, this session plans,
sends and files; it audits and repairs nothing.

1. **Plan**, running no probe, from the signals above, `doctor.py slim`, open issues, open pull requests (drafts
   included) and the recent decisions in `docs/plans/`. One line per area, at most four a round: one to three objects
   no other line has; the theme above that fits them (`slim` and `architecture` also challenge the design blind);
   why now; what it leaves alone, by link (claimed issues, files of open pull requests, settled designs); whether it may
   run heavy passes (replay, build); an estimated cost in time and tokens.
2. **Ask once.** Show the lines and their summed cost. Offer first to run the audits on Gemini (Antigravity) and the
   check on Claude: cheaper, and a second model family checks. Send nothing before the user's yes; they may strike lines.
3. **Send** each line to a fresh session, one that may run heavy passes at a time; where this host cannot start one,
   give the user the prompt to paste. It holds the line, the pinned commit, the budget, at most two passes at once,
   and: use this skill, open no issue or record, hand back `doctor.py report` whole, the confirmed claims with their
   probes, and each remedy apart. A time measured while another session ran is no proof: measure it again alone.
4. **Check, then file.** Merge claims of one cause across sessions. Fresh checkers, at most eight claims each and given
   no remedy, reproduce them on `origin/main` as it is now and answer for each: how often real runs, sources or
   records reach it, as a count, and whether production makes the state the probe set; whether it is decided, claimed
   or in a pull request; whether a restart, retry or later check already repairs it. Then the same checker gets the
   remedy of each that held, and judges it by what the code around it relies on. File what held, with its remedy only
   if that did too, else with what a remedy must keep. The rest goes, with its reason, into the round's one record,
   which holds every session's report and a proposed order of repair.
