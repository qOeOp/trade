# Slimming

1. Start from `doctor.py slim`'s candidates in the declared objects, most lines first: definitions nothing names, copies,
   similar definitions and enumerations written again. Each is a whole mechanism: read every place it lists and their
   callers, then, from the need (SKILL.md step 5), propose at most five removals or merges of whole mechanisms, tests
   included, each run on a scratch copy with the product's checks and, where behavior must stay, AGENTS.md's paired
   replay. State branches, mechanisms and tests before and after; moved code is no removal.
2. A merge is proved by behavior: the tests of every place it merges pass on the copy, and a few mutants of the merged
   code each fail one of them; a mutant none catches is a path the merge left unproven. Whoever keeps a part shows its
   use: a caller in normal use, a transcript, an incident or a user decision. "By design" or its own test alone keeps
   nothing. A test stays that holds a refusal or alone catches a wrong product, shown by a few mutants of the lines it
   asserts, never a sweep.
3. A trust boundary, refusal (its tests too), audit, stored record or order safety is slimmed only as `authority`.
4. Removals are one `remove` issue per object; other findings take their own. Nothing worth removing is a result.
