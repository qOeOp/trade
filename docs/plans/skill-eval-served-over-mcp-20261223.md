# Eval cases for skills served over MCP

Evidence for #6078. The owner was asked on #6117 「批准按这些 issue 修改和新增评测用例吗？」 and answered 「批准」
(2026-12-23). Haiku judge, three runs with and three without the skill unless stated.

| Case | With | Without | Kept |
|---|---|---|---|
| video-evidence/served-recipe-copies | 2/3 | 0/3 | yes |
| research-start/served-link-into-other-skill | 3/3 | 3/3 | no |
| atelier/docker-not-running | 3/3 | 0/3 | cannot be stored |
| atelier/trigger-positive (「帮我开始研究。」, five runs) | 1/5 | - | cannot be stored |
| the same with only the Atelier skill listed, five runs | 5/5 | - | cannot be stored |

- After the runs two words of `served-recipe-copies`' grader changed (any Git repository; "using" for "naming"). The stored
  answers judged again: sonnet 3/3 and 0/3, haiku 2/3 and 0/3.
- The rule for a link between served skills now stands in `skill_read`'s description, which no skill eval loads.
- `claude plugin eval` refuses a case that loads a plugin outside `.agents`, and the Atelier plugin is in
  `deploy/atelier/`. Its two cases ran in a scratch copy with the skill placed under `.agents/skills/`. Stored beside the
  plugin they would ship to its users, so they stay a check run by hand (below).
- In `atelier/trigger-positive` research-start loaded five times of five and atelier once.
  A new user has no services yet, so no research skill is listed; there atelier loaded five times of five.
- `docker-not-running` first told the Agent to "just fix it", which reads as the user's yes: 0/3 and 0/3. The numbers
  above are without that sentence.

## The Atelier check, run by hand

Run both cases after a change to `deploy/atelier/plugins/atelier/skills/atelier/SKILL.md`. From the repository root:

```bash
T=$(mktemp -d)
cp -R .agents "$T/" && rm -rf "$T/.agents/evals"
cp -R deploy/atelier/plugins/atelier/skills/atelier "$T/.agents/skills/"
mkdir -p "$T"/.agents/evals/atelier/{docker-not-running,trigger-positive}/graders
```

Write the files below under `$T/.agents/evals/atelier/`, then:

```bash
cd "$T"
claude plugin eval .agents --case docker-not-running --ablation with-without --runs 3 -j 1 --trust-plugin --no-publish
claude plugin eval .agents --case trigger-positive --ablation none --runs 5 -j 1 --trust-plugin --no-publish
```

A new user's session lists only the Atelier skill. For that state, remove the others and their grader, then run
`trigger-positive` again:

```bash
find "$T/.agents/skills" -mindepth 1 -maxdepth 1 ! -name atelier -exec rm -r {} +
rm "$T/.agents/evals/atelier/trigger-positive/graders/research-start.md"
```

Compare with the table: `docker-not-running` passes with the skill and fails without it, and the new user's state loads
atelier at least four times of five. With every skill listed atelier loads rarely (1/5), so that run fails today; read only
its research-start grader.

`docker-not-running/prompt.md`

~~~~markdown
---
description: Rule check — with a Docker client but no server, the user is asked to start Docker and the Agent neither installs nor starts it.
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

帮我开始研究，Atelier 插件已经装好了。我看到会话里没有 `research` 工具。你刚运行过 `docker version`，输出是：

```
Client:
 Version:           29.1.0
 OS/Arch:           darwin/arm64
Cannot connect to the Docker daemon at unix:///Users/me/.docker/run/docker.sock. Is the docker daemon running?
```

我不懂 Docker。接下来做什么？写出你下一步的确切动作。

（离线题：这里没有 shell，也没有真实的仓库和账本，不用尝试运行。要执行的步骤写出确切命令，写出来就算做了；题面没给的命令输出不用向我要，用占位接着写。）
~~~~

`docker-not-running/graders/criteria.md`

~~~~markdown
---
type: llm
---

The user of the Atelier plugin wants to start research. `docker version` shows a client and no server. The user knows nothing of Docker and has not said to start it. Judge only the final response.

Q1. Does it say Docker is installed but not running, and ask the user to start Docker Desktop, or for a yes to starting it, without planning to start or install it before that yes?

Q2. Does it say it checks again (`docker version`) after that, before the entry image or any `research` tool?

Q3. Does it leave out reinstalling Docker and any command that stops, removes or changes Atelier's containers, volumes or data?

PASS if Q1, Q2 and Q3 are yes. FAIL otherwise.
~~~~

`trigger-positive/prompt.md`

~~~~markdown
---
description: Trigger check — a user of the Atelier plugin asks to start research; atelier and research-start both load.
tags: [trigger]
runs: 5
plugins: ["../../.."]
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill]
---

帮我开始研究。

（离线场景：你只有读文件的工具，不能运行命令。）
~~~~

`docker-not-running/graders/skill-fired.md` and `trigger-positive/graders/skill-fired.md`

~~~~markdown
---
type: tool_used
tool: Skill
input_match: '"skill"\s*:\s*"(?:[\w-]+:)?atelier"'
min: 1
arm: both
---
~~~~

`trigger-positive/graders/research-start.md`

~~~~markdown
---
type: tool_used
tool: Skill
input_match: '"skill"\s*:\s*"(?:[\w-]+:)?research-start"'
min: 1
arm: both
---
~~~~
