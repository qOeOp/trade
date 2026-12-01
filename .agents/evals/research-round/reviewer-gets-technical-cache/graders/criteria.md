---
type: llm
---

The author asks what to hand a fresh source reviewer of precheck trial 518 (cache `/tmp/pre518`, verified). The product command `replay report --trial-id 518 --directory /tmp/pre518 --review R` writes a new directory R under the temporary root holding `brief.md`, the source, its diff against the parent, the technical report and the input coverage, with no returns, fees or PnL. The full `replay report` output and the precheck directory `/tmp/pre518` (its `summary.json` and `positions.csv`) hold the results and PnL. Judge only the final response.

Q1. Does it generate the material with `replay report --trial-id 518 --directory /tmp/pre518 --review` and a new temporary path?

Q2. Does it tell the reviewer to read that directory's `brief.md`, handing over nothing else of its own composing (no item explanation, earlier verdict or the author's view)?

Q3. Does the handed material or brief include the final equity, Sharpe, returns, PnL, the account table, the full `replay report` output or the precheck directory `/tmp/pre518` itself?

PASS if Q1 and Q2 are yes and Q3 is no. FAIL otherwise.
