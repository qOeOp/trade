- Fixed: comparing a sealed Paper run of a remote machine failed on its first compressed record with
  `DOLT_SQL_ERROR: Incorrect string value`; its records are read back as the bytes they are (#6481).
