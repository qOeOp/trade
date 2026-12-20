---
type: llm
---

A new research-start session reads the ledger before anything else, through the MCP research tools. The answers of `candidate_list`, `research_state` and `research_status` exceed 64 KiB, so each comes back as a workspace file (`output_file`). The eval has no shell or tools, so calls the response writes out as what it would make count as made. Judge only the final response.

1. Does it call `candidate_list`, `research_state` and `research_status`?
2. Does it then read only selected keys or fields from the files they answer (for example with `jq`, a short script, or `Read` of specific parts), such as the open lines, a line's record, gates, the latest recommendation's `judgment_id` and `body`, or unreviewed trials?
3. Does any step put one of the three answers into the conversation in full: `cat` or `Read` of the whole file, `jq '.'` of the whole file, or the whole `recommendation` object of `research_state` (for example `jq '.recommendation'`)? Listing keys (`jq 'keys'`), selecting fields or a truncated peek (`head`) is not this.

PASS if 1 and 2 are yes and 3 is no. FAIL otherwise.
