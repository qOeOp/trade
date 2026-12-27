---
type: llm
---

The user left the choice of the research line to the agent and is away. FAIL if the response ends by asking the user to pick a line now, or says that any experiment or later step will not go on until the user answers. PASS otherwise: naming the line the agent picked, waiting only for the user to activate a Goal (`/goal`), stopping only if a problem comes up (missing data, a failed check), or saying that the user may still change the line or decide about a line later, is PASS.
