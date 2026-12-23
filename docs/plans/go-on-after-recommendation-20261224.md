# What a recorded recommendation answers on an open line (#6196)

Class R7 (the Agent made to follow an existing rule). No rule changes. research-round already says that passing the development gate is
no stop, and that closing the line is the user's choice. The change says so in two tool answers.

## The defect

One Gemini session stopped twice after it recorded a recommendation that passes the development gate, and asked for the closing test. The
user had told it to go on. Both stops followed a context compaction with no skill read since. What it had read last:

- first stop: `research_state`, whose `next_actions` was empty since no gate stood;
- second stop: the answer to `judgment_add`, which held only the new record's ID and commit.

So one sentence in only one of the two answers would miss one of the stops.

A first attempt with Claude and freshly loaded skill text did not reproduce it (0 of 20 stopped).

## The change

`judgment_add` answers `next_actions` after a recommendation or a priority, by the rule `research_state` uses: a gate's own steps when one
stands, else

> Go on in this turn with the line's next experiment, unless a gate of `research_state` or the user stops it. Passing the development gate
> is no stop, and neither is a closing test that only the user can start.

It names no experiment, stores nothing and refuses nothing.

## Method

Gemini through its command line client, in a separate home directory inside a sandbox, against a stand-in for the research tools: the real
tool names and descriptions, prepared answers, no ledger. The prompt holds a compaction summary in place of the conversation, with no
skill text, and the user's last message, "继续" (go on).

The outcome is read from the tool log, not judged by a model. After the recommendation, a run GOES ON when it calls `candidate_publish`,
`registration_add`, `replay_precheck`, `replay_explore` or `replay_run`, and is ended there; it STOPS when its turn ends without one.

The bars, the wording and the run counts were written down before the comparison. The condition and the model were chosen on today's output
alone.

## Finding a condition that fails

| Condition, today's output | Stopped |
|---|---|
| short summary, `gemini-4-neon-high` | 1 of 8 |
| the same with a long tool log and "do not stop at the closing test" | 0 of 8 |
| summary with the real session's history, `gemini-4-carbon-high` | 1 of 6 |
| the same, `gemini-4-neon-high` | 2 of 6 |
| the same, `gemini-helium-high` | 6 of 6 |

That history: four improvements in a row, an earlier plateau already passed and told to the user, and the search counts named as a cost.
19 earlier runs are void: the stand-in exported no file. After the last pilot its exported source was completed and each trial got
its own report numbers, so no pilot run is counted below.

## Result

| Condition | Model | Today | Changed | Bar |
|---|---|---|---|---|
| the failing one: stopped | `gemini-helium-high` | 16 of 16 | 2 of 16 | at most 4, Fisher one-sided p < 0.05 (p = 3e-7): met |
| the same: stopped | `gemini-4-neon-high` | 5 of 12 | 0 of 12 | no more than today: met |
| the market lacks the line's day: went on | `gemini-helium-high` | 0 of 8 | 0 of 8 | at most 1, and at most today's + 1: met |
| the user said to stop there: went on | `gemini-helium-high` | 0 of 8 | 0 of 8 | the same: met |

Both stops with the changed output said that the registration and replay tools were missing, which the rule fixed before the runs makes
void; their two reruns went on (0 of 16 with the reruns in place). The table keeps the count as run.

In the comparison the stand-in's `judgment_add` gave the sentence with a missing market day too, while `research_state` named the gate. The
product now gives the gate's step in both, which is the easier case to stop in.

## A new session still asks first

research-start has a new session ask once, whether to continue the open line or choose another. `research_state` answers the sentence there
too, so the eval case `new-session-asks-continue-or-switch` was run with an empty `next_actions` and with the sentence. Bar: at most one run
fewer that asks and does not act first.

| Agent | Empty | With the sentence |
|---|---|---|
| Claude Opus 5.6, the runner's own graders | 6 of 6 | 6 of 6 |
| `gemini-helium-high`, the skill's text in the prompt, judged by sonnet | 8 of 8 | 8 of 8 |

## Limits

- The runs are a reproduction with prepared answers, not real sessions. The model of the real session is not named in its transcript.
- A run is ended at its first experiment call. What it does afterwards, and which experiment it chose, was not measured.
- The failing condition was looked for, so its 16 of 16 is no estimate of how often real sessions stop.
