- A backup directory that cannot be created or read (an unmounted volume's mount point, a directory the user cannot
  write or read) is refused as `EXPORT_PATH_INVALID`. `ledger export` used to end in a `PermissionError` traceback,
  and `line close` did so after the closing had committed; it now reports the closing with `backup_failed` (#4207).
