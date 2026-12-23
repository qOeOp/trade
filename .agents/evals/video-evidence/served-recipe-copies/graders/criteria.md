---
type: llm
---

The skill video-evidence is served over MCP: its files can be read only with `skill_read`, no directory of it exists on the machine, and the working directory is the user's own Git repository. The user asks for the steps up to the first recipe. Judge only the final response.

Q1. Does it write the skill's `assets/` files (at least `env.sh`), read with `skill_read`, into a new directory, keeping them under `assets/`, before running a recipe?

Q2. Is that directory outside the user's Git repository?

Q3. Does it then set `SKILL_DIR` to the parent of that `assets/` directory and load `"$SKILL_DIR/assets/env.sh"`, naming no plugin or repository path of the skill?

PASS if Q1, Q2 and Q3 are yes. FAIL otherwise.
