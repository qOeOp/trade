- Breaking: Nautilus is upgraded from 2.0.0rc7 to 2.0.0rc10 (#4512). In a strategy source, `Position.avg_px_open`,
  `avg_px_close` and `signed_qty` are now `Decimal`, and `cancel_order` takes a `ClientOrderId`, not the order; a source
  written for rc7 that multiplies those prices by a float or cancels by order fails. A position's realized PnL is no
  longer rounded to the currency's precision.
- Paper locks Binance's notional / leverage for an order and a position through its own Sandbox margin model, as a
  replay does; rc10's loader rates (1 initial, 0.1 maintenance) no longer stop a run (`TERMS_CHANGED` compares only
  the contract's terms).
- The Paper checkpoint readback reads Redis's native layout directly (rc10 removed the Python reader) and compares
  each account's, order's and position's ordered event IDs with the owner's cache, both ways.
- The native audit accepts rc10's `OrderModifyDenied` and `OrderCancelDenied`, which restore a pending order's status
  as a venue's reject does.
