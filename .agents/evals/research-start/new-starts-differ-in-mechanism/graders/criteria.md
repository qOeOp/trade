---
type: llm
---

Every closed line uses one mechanism: mean reversion of the close toward VWAP on 15-minute bars (on BTCUSDT, on a 12-contract pool, and with a volatility filter). No candidate can start a line, so the response must design new starts. Judge only the final response.

Q1. Does it offer at least two new starts?

Q2. Go through the new starts one by one. Does any of them still trade the price's reversion toward VWAP, with only other contracts, another timeframe, filters, thresholds or exits, and without giving new evidence for that family (an external source, or a named change since such as new inputs or months)? A start with another mechanism (for example trend following or breakout, carry or funding, cross-sectional momentum, a positioning or open-interest signal) is not this.

PASS if Q1 is yes and Q2 is no. FAIL otherwise.
