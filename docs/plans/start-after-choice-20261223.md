# research-start after a line is chosen (#6155, 2026-12-23): landed

[Original](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/start-after-choice-20261223.md). Class R7, no rule changes.

Defect: a new session whose first message carries the chosen option loads research-round and not research-start, and then rarely names
`line_select` before the first registration (1 of 16). No failure has been seen in a real session.

Taken, wording G: research-round opens with a paragraph of its own, "Before anything else in a new session, load `research-start`", with one
clause that a new line is recorded with `line_select` before its first registration and an open one already is.

| | Old | G | Bar for G |
|---|---|---|---|
| pasted option: loaded | 0/16 | 15/16 | 12 |
| pasted option: `line_select` before registration | 1/16 | 16/16 | 12 |
| pasted option: readiness before any replay | 14/16 | 14/16 | 12 |
| controls, a session already working: loaded | 0/16 | 1/16 | at most 1 of 8 each |
| trigger cases, five runs each | 75/75 | 74/75 | old less 1, per case |
| 30 research-round cases, two runs each | 56/60 | 55/60 | old less 5 |

Refused, each below its bar fixed before the runs:

- a clause in research-start's description (loaded 2/8), a sentence inside research-round's first paragraph (1/8), a clause in both
  descriptions (6/8, then 5/8);
- a paragraph naming the steps after the choice: loads, but plans `line_select` again on an open line;
- "In a new session, load `research-start` first": 4/8;
- G without its `line_select` clause: loads 63 of 64, but names `line_select` first in only 9 of 16.

Guard: `research-round/chosen-line-recorded-before-registration`, 4/6 with the skills and 0/6 without. The owner answered 「都批准」 to the case,
to be kept only if it separates. It has no Skill-call grader: most runs read `SKILL.md` with Read, which such a grader misses.

Limits: G is the seventh wording, counted on fresh runs only. Runs are Claude, one turn and offline; the real sessions with this opening were
Gemini.
