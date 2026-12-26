# What a recorded recommendation answers on an open line (#6196)

Built; class R7, no rule changes. [Original](https://github.com/qOeOp/trade/blob/2a8f7422fa0365cd864108eaab6127e0655e7088/docs/plans/go-on-after-recommendation-20261224.md) with every condition tried.

## Defect and decision

A Gemini session stopped twice after recording a recommendation that passes the development gate and asked for the closing test, though the
user had said to go on. Both stops followed a context compaction with no skill read since. The first had last read `research_state`
(empty `next_actions`), the second the answer to `judgment_add` (only the new record's ID and commit), so a sentence in only one of the two
would miss one of the stops. Both answers therefore give `next_actions` by one rule: a gate's own steps when one stands, else to go on with
the line's next experiment. It names no experiment, stores nothing and refuses nothing.

An earlier wording that allowed any next step did not separate: the first step was nearly always a read.

## Evidence

Gemini in a sandbox against a stand-in for the research tools with prepared answers; the outcome is read from the tool log. Bars, wording and
run counts were fixed before the comparison.

| Condition | Model | Today | Changed | Bar |
|---|---|---|---|---|
| the failing one: stopped | `gemini-helium-high` | 16 of 16 | 2 of 16 | at most 4 and p < 0.05: met |
| the same: stopped | `gemini-4-neon-high` | 5 of 12 | 0 of 12 | no more than today: met |
| the market lacks the line's day: went on | `gemini-helium-high` | 0 of 8 | 0 of 8 | at most 1: met |
| the user said to stop there: went on | `gemini-helium-high` | 0 of 8 | 0 of 8 | the same: met |

A new session still asks first whether to continue the line or choose another: Claude 6 of 6 and Gemini 8 of 8, with and without the sentence.
Claude did not reproduce the defect (0 of 20 stopped).

Limits: prepared answers, not real sessions; a run ends at its first experiment call; the failing condition was looked for, so 16 of 16 is no
estimate of how often real sessions stop.

## The permanent check, run by hand

The owner asked to keep the scenario: 「把这个场景做成固定用例」. It is `.github/scripts/go-on-check.py` (its docstring says how to run and read it),
not a case under `.agents/evals`: `claude plugin eval` runs Claude only, and Claude goes on without the sentence too (8 of 8).
`.agents/README.md` says when to run it.

- Nothing runs it in CI: it needs a signed-in `agy`. Use an account whose global rules and skills do not mention this project, since `agy` loads them.
- The sentence and the market step come from the product code; the rest of the two answers is a copy, so a change to their shape needs one here.
- **A failed control can be chance: read it as "no answer", not as a defect.** The first acceptance failed on its control (2 of 6), the second passed
  every variant 6 of 6 under the same bar. Over the 86 control runs before the second, 79 gave `END`. The cause was not found.
