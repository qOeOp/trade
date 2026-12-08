- Paper (fix): the recorder's timer checks the native cache, the recovery deadline and contract breaches before it
  releases the entries whose terms read is done, so an entry read on the tick the cache died or a contract was
  breached is journalled as not sent instead of reaching the Sandbox (#5014).
