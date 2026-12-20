The MCP service gains `market_lifecycle`, and `market_coverage` takes `lifecycle_bundle`. mcp has no internet, so
`market lifecycle` there asks market-import for the Binance announcements it lacks (`$TRADE_DATA/notice-requests`) and
answers `NOTICE_PENDING` until market-import has fetched them from the CMS API into `$TRADE_DATA/notices`, which mcp
mounts read-only. `market follow` gains `--notice-requests` and `--notice-cache`.
