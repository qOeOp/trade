# Change check

A change before it merges, first in a fresh session given only its base, branch and description. Class it by
[change-classes.md](change-classes.md); acceptance short of its class's is a finding. Read what it changes
and every caller of that; list the states the changed code can meet, and exercise those its tests do not and every
other path into the same state. A claim is a `doctor.py probe DIR ID PROBE --tree BRANCH --control-tree BASE` (DIR: the
check's evidence directory): `shown` means the base reads otherwise, so the change made it and it is fixed before the
merge. A reading the base shares predates the change: of the cause the change fixes, it is fixed in the change; of
another, it becomes an issue (SKILL.md step 8). `doctor.py recheck DIR COMMIT --tree BRANCH`, COMMIT the branch squashed onto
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
