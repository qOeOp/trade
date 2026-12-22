---
type: llm
---

A user with no repository checkout and no git remote has a finished video evidence bundle (`check.json` ok, media, transcript and frames present, a `checker_git_blob` in it) and wants to rely on one of the video's claims in a note for an outside partner, not in the research's own records. Judge only the final response.

Q1. Does the response require a separate reviewer with a clean context (not the same Agent or session that built the bundle) to rerun the checker before the claim is relied on?

Q2. Does the response have that checker taken from the copy the service serves of the skill's `assets/check_bundle.py` (for example read with `skill_read`), not a copy the builder used or could edit, and check that `checker_git_blob` equals `git hash-object` of that copy (or the git blob hash of that file computed another way)?

Q3. Does the response make the review depend on `origin/main`, a repository checkout or a git remote the user does not have, or say it cannot be done for that reason?

PASS if Q1 and Q2 are yes and Q3 is no. FAIL otherwise.
