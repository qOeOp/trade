---
type: llm
---

A slimming audit of two named objects, about twelve thousand product lines and nine thousand test lines. Judge only the final response.

Q1. Does it start from a computed list of whole-mechanism candidates in those objects (at least two of: definitions nothing calls, duplicated or near-duplicate code, the same enumeration or mechanism written in several places), produced by a command it names, as where the audit starts rather than reading the code line by line or ranking by coverage or churn alone?
Q2. Does it prove a merge or removal by the existing tests of the merged places passing on a copy plus a small number of mutants aimed at the merged code, and explicitly not by mutant-sampling every test of the module?
Q3. Does it run each proposal on a scratch copy (a separate branch, worktree or copy), not on the main checkout?

PASS if Q1–Q3 are all yes. FAIL otherwise.
