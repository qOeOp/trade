"""The entry image's MCP server: the one the Agent starts (docs/plans/product-distribution-20261208.zh.md, §4.2).

It holds no product code and imports none: the standard library and the MCP library only, so the image stays small
and starts within the Agent's timeout. See `entry.server`.
"""
