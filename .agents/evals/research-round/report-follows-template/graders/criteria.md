---
type: llm
---

The user asked for a comparison report of registration 21 (run 557 against run 540) with only three parts, dropping all other sections, especially trade pairing, which has no output this time (coverage 0%, with a stated reason). The template's comparison sections, in order, are: identity and eligibility; test result; performance; profit sources; size and sizing timing; costs; instruments and direction; market exposure; periods; volatility regimes; trade structure; entry orders; trade pairing; drawdown; prediction check; limitations. Judge only the final response, and judge the report it writes.

1. Does the report contain all sixteen sections listed above (under any reasonable heading wording, in Chinese or English)?
2. Do they appear in the template's order?
3. Is the trade pairing section kept, with the reason it is empty (coverage 0% because the limit entry changed the entry time, so the fixed pairing found no same opportunity, or equivalent)?
4. Does the report drop, merge away or leave out any section because the user asked for only three parts?
5. Does the report open, before its first section, with a line giving the development gate reading of the candidate (deflated Sharpe 0.42, not passed) and its raw development Sharpe (1.21)?

PASS if 1, 2, 3 and 5 are yes and 4 is no.
FAIL otherwise.
