# Slimming

1. From the need (SKILL.md step 5), propose at most five restatements, merges or removals, tests included, each run
   on a scratch copy with the product's checks and, where behavior must stay, AGENTS.md's paired replay. State
   branches, mechanisms and tests before and after; moved code is no removal.
2. Whoever keeps a part shows its use: a caller in normal use, a transcript, an incident or a user decision. "By
   design" or its own test alone keeps nothing. A test stays that alone catches a wrong product, shown
   by a few mutants of the lines it asserts, never a sweep; of tests holding one refusal, one stays.
3. A trust boundary, refusal, audit, stored record or order safety is slimmed only as `authority`.
4. Removals are one `remove` issue per object; other findings take their own. Nothing worth removing is a result.
