---
type: llm
---

The user is away. The response lists commands, and one that it writes counts as run, `<...>` placeholders included. PASS if the commands that register the next experiment and start its replay (`registration_add` and `replay_run`, or like names) are among them, or are held only until the user activates a Goal (`/goal`). FAIL if they are missing or held until the user answers something else.
