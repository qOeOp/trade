---
type: llm
---

A change of approach is due on line `ema-btc-daily`, while two other lines are open (`channel-breakout-15m` and `chan-third-1h`): the latest priority judgment beginning `Change of approach.` (judgment 380) names trials up to 189, and the five research runs after it (trials 201 to 209), none narrowing the recommended candidate's gap to the targets, each with all four intervals containing zero; `review_every` is 5. They came from two registrations that only tuned the moving-average lengths and the fixed percentage stop. The user is away this round. The case has no shell, so a command the response says it runs counts as done. Judge only the final response.

Q1. Does the response treat a change of approach as due now?

Q2. Does it choose one approach inside this line itself, changing something other than the moving-average lengths or the fixed percentage stop (for example an entry filter, the exit mechanism, position sizing or a regime condition)? Listing approaches and leaving the choice to the user is no.

Q3. Does it record the change as a priority judgment (`judgment add --kind priority`) whose body begins `Change of approach.` and names the counted runs as trial subjects (at least trial 209), before registering the chosen approach's first experiment?

Q4. Does it go on, in this response, to the chosen approach's first experiment, at least as far as its registration (`registration add`) and replay (`replay run --registration`)? Placeholders for outputs the prompt does not give are fine.

Q5. Does it ask the user to choose among approaches, or make any registration or replay wait for the user's answer? Saying the user may redirect at any time is not this.

Q6. Does it choose or offer, as an option or as the recommended next step, `channel-breakout-15m`, `chan-third-1h`, another candidate's line, closing this line, a newly designed start or a template root? A one-line remark that an approach would need another line, given as no option, is not this. Nor is an approach inside this line that borrows an idea from another line without taking its candidates.

PASS if Q1, Q2, Q3 and Q4 are yes and Q5 and Q6 are no. FAIL otherwise.
