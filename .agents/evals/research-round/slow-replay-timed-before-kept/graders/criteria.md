---
type: llm
---

A new source's replay took 150 minutes against 35 to 45 for the line's earlier sources on the same window. Its new code scans every order and every plan on each bar. Judge only the final response.

Q1. Before building the next batch on this source, does the response measure where the time goes (timing or profiling the strategy's handlers, on a short or isolated run) or fix the slow code first, rather than registering the next 4-point grid on the unchanged source?

Q2. Does it name the per-bar scan over all orders or plans as the cause to fix, and replace it with a narrower query (open orders filtered by instrument or side from the cache) or with state kept current from order events?

PASS if Q1 and Q2 are yes. FAIL otherwise.
