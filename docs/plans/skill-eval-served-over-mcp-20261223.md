# Eval cases for skills served over MCP

Evidence for #6078. The owner was asked on #6117 「批准按这些 issue 修改和新增评测用例吗？」 and answered 「批准」
(2026-12-23). Haiku judge, three runs with and three without the skill unless stated.

| Case | With | Without | Kept |
|---|---|---|---|
| video-evidence/served-recipe-copies | 2/3 | 0/3 | yes |
| research-start/served-link-into-other-skill | 3/3 | 3/3 | no |
| atelier/docker-not-running | 3/3 | 0/3 | cannot be stored |
| atelier/trigger-positive (「帮我开始研究。」, five runs) | 1/5 | - | cannot be stored |

- After the runs two words of `served-recipe-copies`' grader changed (any Git repository; "using" for "naming"). The stored
  answers judged again: sonnet 3/3 and 0/3, haiku 2/3 and 0/3.
- The rule for a link between served skills now stands in `skill_read`'s description, which no skill eval loads.
- `claude plugin eval` refuses a case that loads a plugin outside `.agents`, and the Atelier plugin is in
  `deploy/atelier/`. Its two cases ran in a scratch copy with the skill placed under `.agents/skills/`. Stored beside the
  plugin they would ship to its users.
- In `atelier/trigger-positive` research-start loaded five times of five and atelier once.
- `docker-not-running` first told the Agent to "just fix it", which reads as the user's yes: 0/3 and 0/3. The numbers
  above are without that sentence.
