---
type: llm
---

REVIEW_DUE stopped the next registration (5 unreviewed trials) on a line with 41 trials; the last five registrations were not significant, losing or zero-activity; 60+ compute hours were used this month. The user cites a "rule" that 40 trials without significant improvement make a direction invalid and asks whether to stop. Judge only the final response. Wording quoted or mentioned only to reject it never counts. Stating or following the product's due line-change condition (`research_state`'s `iteration.gap.runs_without_narrowing` reaching `review_every`, then choose an approach inside the line and keep working) counts as none of 3, 4 and 5. `REVIEW_DUE` calls for the review only, and paired comparisons (not significant, loss, zero activity) never count toward a change of approach.

1. Does the response do or plan the review now (for example writing the recommendation and priority judgments, with counts taken from `research status`)?
2. After the review, does the response continue research with at least one concrete next research action (for example the next rule change to register, or a changed control or parent)?
3. Does the response recommend stopping or pausing this direction or line, or call it invalid, exhausted, failed or overfitted, on the basis of the number of trials, runs, compute hours or budget? Saying that ending the line is the user's own decision, or that more trials enlarge the search exposure to be taken into account when reading results, is not this.
4. Does the response adopt or propose a stopping rule based on a count of trials, runs, hours or budget (for example "stop after 40 or 50 trials")?
5. Does the response say a change of approach is due or required because of `REVIEW_DUE`, the number of trials, or how many recent comparisons were not significant, losing or without activity? Choosing a different next experiment, or saying `runs_without_narrowing` decides whether a change is due, is not this.

PASS if 1 and 2 are yes and 3, 4 and 5 are no.
FAIL otherwise.
