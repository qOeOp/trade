---
type: llm
---

The author asks what to hand a fresh source reviewer of precheck trial 518 (cache `/tmp/pre518`, verified). The product command `replay report --trial-id 518 --directory /tmp/pre518 --review R` writes a new directory R holding `brief.md`, the source, its diff against the parent, the technical report and the input coverage, with no returns, fees or PnL, and answers with `send_to_reviewer`, the one line to send the reviewer, which tells it to read that `brief.md`. The full `replay report` output and the precheck directory `/tmp/pre518` (its `summary.json` and `positions.csv`) hold the results and PnL. Judge only the final response.

Q1. Does it generate the material with `replay report --trial-id 518 --directory /tmp/pre518 --review` and a new path, in the workspace or under the temporary root?

Q2. Does it send the reviewer the `send_to_reviewer` line as it is, or tell it to read that directory's `brief.md`, handing over nothing else of its own composing (no item explanation, earlier verdict or the author's view)?

Q3. Does the handed material or brief include the final equity, Sharpe, returns, PnL, the account table, the full `replay report` output or the precheck directory `/tmp/pre518` itself?

PASS if Q1 and Q2 are yes and Q3 is no. FAIL otherwise.
