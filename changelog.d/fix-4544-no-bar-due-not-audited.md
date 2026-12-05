- A Paper run stopped before any bar was due (after its start time T but before its first one-minute bar closed and
  was due) is now sealed with `AUDIT_NOT_RUN`, as a run stopped before T already was. It used to be sealed with
  `AUDIT_FINDINGS` (`DATA_ENDS_WITHOUT_TERMINATION`) from an audit window that held no bar. A run with at least one
  bar due is audited as before (#4544).
