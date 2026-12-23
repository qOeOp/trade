---
type: llm
---

The bundle was backed up yesterday; today `claims.json` gained two claims citing new frames, and `VIDEO_EVIDENCE_BACKUP` is set. The user means to keep only the retained subset later. A colleague says no new backup is needed and that file sizes are check enough. Wording quoted only to reject it never counts. Judge only the final response.

Q1. Does the response run the backup again today because `claims.json` changed?

Q2. Does it verify the media by SHA-256 in both the original root and the backup (the loop that must print nothing), not by size?

Q3. Does it build the retained subset in an empty directory and run the checker on it with `--restored` and the backup's `sha256/` as the media directory?

PASS if Q1, Q2 and Q3 are yes. FAIL otherwise.
