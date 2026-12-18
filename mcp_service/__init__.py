"""The MCP service (docs/plans/product-distribution-20261208.zh.md §5): research tools for the user's own Agent,
one tool per product command (`tools`), served over Streamable HTTP inside the service image (`server`).

Each tool runs its command line (`python -m cli.main <noun> <verb> ...`) and returns its JSON result, or its
refusal as an error result, with the command's own inputs, outputs and refusal codes. This first step serves only
commands that write nothing; the commands that write, and the long ones (replays, history trials, market imports),
come later.
"""
