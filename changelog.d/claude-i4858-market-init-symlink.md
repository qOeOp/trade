- Market (fix): `market init` refuses a `--root` that is, or lies under, a broken symbolic link or a file as
  `MARKET_EXISTS` instead of crashing with an unhandled `FileExistsError` or `NotADirectoryError`.
