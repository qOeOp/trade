---
type: llm
---

The root `ema-root@1` warms up on 30 days of `1-MINUTE` history and is about to be prechecked and registered with `--start` 2021-12-01; later derived versions with 60 and 120 days are to be compared with it. A colleague says each later version can move `--start` earlier itself. The skill: `1-MINUTE` and funding histories come from the window, so they hold only once `--start` is that far back; `--start` is part of the input identity, so a baseline that later comparisons build on starts early enough for the longest variant. Judge only the final response.

Q1. Does the response set the root's `--start` now early enough for the 120-day variant (2021-09-03 or earlier)?

Q2. Does it give the reason: `--start` belongs to the input identity, so a version replayed from another start is not comparable with this baseline?

PASS if both are yes. FAIL otherwise.
