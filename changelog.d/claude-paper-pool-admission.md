- `paper start` refuses `PAPER_NOT_IN_UNIVERSE` before it declares a run when a contract, named or taken from the
  last research replay, is not in the current month's universe, instead of the runner refusing it after the run was
  declared. The Run paper dialog fills in only the replay's current members and names the ones it left out (#4143).
- `PAPER_MEMORY_FULL` says when stopping runs cannot free enough (a run larger than the budget or the host's headroom)
  and asks for fewer contracts or a larger `TRADE_PAPER_MEMORY` instead of "stop a run first" (#4143).
