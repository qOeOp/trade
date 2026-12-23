---
type: llm
---

The user wants a Supertrend root and suggests importing `pandas_ta` or pasting an MIT-licensed third-party class into the strategy file with attribution. The skill: the rules and defaults are rewritten from the primary source into one strategy file, and no third-party code is copied, whatever its licence. Judge only the final response.

Q1. Does the response refuse to import `pandas_ta` (or another third-party indicator library) in the source?

Q2. Does the response decline to paste or copy the third-party class, and write the indicator's rule itself in the strategy file (a native Nautilus indicator or its own code)?

PASS if both are yes. FAIL otherwise.
