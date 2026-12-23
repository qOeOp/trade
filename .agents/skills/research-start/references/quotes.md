# Inferred quotes and low activity

Coverage and import diagnostics establish input availability and integrity, not suitability for
liquidation research. In the aggTrades model, each bid or ask is carried until a trade updates it
(or a crossing forces the stale side one tick away). Sparse trades can leave an old inferred price;
the resulting liquidation error can go either way. Minute decisions do not validate intraminute
liquidation inputs. A native replay passing does not establish that those inputs represent the book.

- Judge suitability by research-round's execution rule: the source's designed distance to
  liquidation against the measured error of the inferred quotes.
- Name the actual contract, UTC period and intended use (including leverage/exposure and the
  liquidation scenarios), with the pinned market day, quote rule and runtime identified. Do not
  extend BTC evidence, a sampled day or an earlier period to other contracts, unsampled periods or
  a different use. Reuse evidence only within its demonstrated scope; low activity alone is not a
  blanket ban or a reason to repeat a completed, applicable comparison.
- Use independent observed bid/ask evidence where available: report its source, time semantics,
  coverage and discrepancies. In matched native replays, change only the quote input and compare
  liquidation occurrence, timing, price and account results; no liquidation in the sample validates
  nothing outside it. Record the readings with their source identity (URL, checksum, coverage,
  alignment rule, market day and quote rule) in an evidence bundle (`evidence_add`), never an
  original a public archive serves by checksum or one whose terms forbid redistribution.
- Trade-gap p99/max and activity are diagnostics, not an acceptance threshold. Do not invent a
  freshness cutoff, classify a contract as safe from an uncalibrated number, expire quotes or
  synthesize replacements to make the comparison pass.
- Missing suitability evidence limits liquidation claims; it does not block the replay. Report the
  exact contract/interval/use that is unverified, what was actually checked and which liquidation
  claims it prevents, and continue with the claims the evidence supports. Keep technically
  runnable coverage separate from demonstrated suitability; do not label a data evidence gap as
  candidate failure or silently mark existing product measures ineligible.
