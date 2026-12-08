- Deploy (fix): the cutover into v0.7 archives every deployment's market directory (but its lock) and market import
  builds it anew from the deployment's range, whatever its universe rule (#5095). v0.7 stores months already held
  differently: 1-minute klines from both archives with REST settling them (#5091, #5096), which corrects 2023-11,
  2024-10 and 2025-01. A later line rebuilds again only when its own import does the same (`market/files.py`
  `REBUILT_LINE`). Upgrading drops the old market from use: it stays in the archive until the next generation.
