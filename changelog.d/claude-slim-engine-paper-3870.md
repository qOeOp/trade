- Paper: one session gate (`Session.command`) decides whether a source's cancel, position close or market exit is
  sent during a recovery, reached through the shared `unsent.Waiting` hook; the order-rule check that sends a refused
  entry at once is back in `submit_order`; `PaperInputs` keeps one start field, `input_start_ns`. No behavior change
  (#3870 A1–A3).
