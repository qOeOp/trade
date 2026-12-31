# Skills and evals

`.agents/` is the plugin root (manifest `.claude-plugin/plugin.json`): skills under `skills/`
(`.claude/skills` links here), their eval suites under `evals/<skill>/`, where the runner needs them.
Run suites from the repository root: `claude plugin eval .agents`.
The skills serve every supported Agent (Claude Code, Codex, Antigravity), but evals run with Claude only.
A case's `graders/skill-fired.md` is a link to its suite's `skill-fired.md` (the runner follows links);
a case whose check differs keeps its own file.
Each suite has a `trigger-positive` and a `trigger-negative`: `tags: [trigger]`, `runs: 5`, `max_turns: 12`, a prompt that
never names the skill, and one Skill-call grader per skill (`min: 1` for one that should fire, `max: 0` for one that
should not; a case with only the latter also has `plugin-loaded.md`). A boundary between two skills is a further `trigger-<name>` case with a grader for each.
The Atelier skill (`deploy/atelier/`) has no suite here: a change to its `SKILL.md` reruns two cases by hand
([how](../docs/plans/skill-eval-served-over-mcp-20261223.md#the-atelier-check-run-by-hand)).
A change to `GO_ON`, `CHANGE_DUE` or `MARKET_STEP` (`report/status.py`), or Agents on a new Gemini model, runs `.github/scripts/go-on-check.py` by hand
with Gemini (30 runs, about 8 minutes): a compacted session goes on after a recommendation, and stops on the user's word or a missing market day, and records a due change of approach.

Skill text is product code. Only a skill's frontmatter description loads into every session; its
body and references load when it triggers. A skill change restates or deletes what it supersedes,
states its net words, checks that what it names exists and is not said elsewhere, and runs the eval
cases it adds or changes, those `python .github/scripts/eval-cases.py` lists (cases citing a name
from a changed paragraph) and those whose `description` states a rule it changes or removes (the
script names the paragraphs it finds no case for: `grep '^description:' .agents/evals/*/*/prompt.md`); cases it makes wrong
are fixed in their own PR. A skill's `SKILL.md` is its entry and points down to its references,
templates and assets; they never point back up (owner, 2026-12-21): none names its own `SKILL.md` or
its own skill or leans on text only `SKILL.md` holds, and a fact one needs lives in it. They may name
a sibling or another skill, never in a cycle (`.github/scripts/skill-names.py` rule 4). Runner votes are a coarse
read; to keep or delete a rule or case, re-judge stored answers per question, on stdin, with
`claude -p --model {sonnet,haiku} --setting-sources '' --tools ''`.
