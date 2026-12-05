- A Paper run stopped before its start time T is now sealed with `AUDIT_NOT_RUN`. It used to be sealed with
  `AUDIT_FINDINGS` (`DATA_ENDS_WITHOUT_TERMINATION`) from an audit window after a T it never reached. A run that
  reached T is audited as before (#4533).
