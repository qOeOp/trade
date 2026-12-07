- Market (fix): `market init` refuses a `--root` that is a broken symbolic link as `MARKET_EXISTS` instead of crashing
  with an unhandled `FileExistsError`.
