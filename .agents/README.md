# Skills and evals

`.agents/` is the plugin root (manifest `.claude-plugin/plugin.json`): skills under `skills/`
(`.claude/skills` links here), their eval suites under `evals/<skill>/`, where the runner needs them.
Run suites from the repository root: `claude plugin eval .agents`.
The skills serve every supported Agent (Claude Code, Codex, Antigravity), but evals run with Claude only.
A case's `graders/skill-fired.md` is a link to its suite's `skill-fired.md` (the runner follows links);
a case whose check differs keeps its own file.

Skill text is product code. Only a skill's frontmatter description loads into every session; its
body and references load when it triggers. A skill change restates or deletes what it supersedes,
states its net words, checks that what it names exists and is not said elsewhere, and runs the eval
cases it adds or changes, those `python .github/scripts/eval-cases.py` lists (cases citing a name
from a changed paragraph) and those whose `description` states a rule it changes or removes (the
script cannot match prose: `grep '^description:' .agents/evals/*/*/prompt.md`); cases it makes wrong
are fixed in their own PR. Runner votes are a coarse
read; to keep or delete a rule or case, re-judge stored answers per question, on stdin, with
`claude -p --model {sonnet,haiku} --setting-sources '' --tools ''`.
