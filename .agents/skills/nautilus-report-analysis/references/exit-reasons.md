# Exit reasons

- The single-run report (`replay_report` with `trial_id`) gives each closing order type's closed net
  PnL as `top_exit_share.exit_net`, open cycles excluded: read that split there, never recompute it.
- For a split it does not give (by entry type, by closing tag, or with its parts apart), build the
  table from the tables' cycles of an eligible run: one row per entry type, the entry order's tag
  other than `plan:` (orders need the kept or a reproduced directory; a cycle finds its entry order
  by its `plan_tag`, one per signal and so never a row, or by its opening fill), one
  column per exit category, each cell the closed count and closed net PnL with price PnL,
  commissions and funding apart. The exit category is only the closing order's tag
  (`closing_order_tag`, `exit:` tags by research-round's strategy authoring) or, untagged, its order
  type (`closing_order_type`), never the sign of PnL or a price level.
  That is the last closing order; a split exit's earlier orders are in the reproduced native orders.
  An untagged close at delisting belongs to a plan only when it matches the settlement event, cycle
  and plan uniquely; otherwise it is "unattributed". Open positions get their own row, in no exit
  category. Totals equal `reconciled`. When the plan readings are masked, give the
  reason and no table.
