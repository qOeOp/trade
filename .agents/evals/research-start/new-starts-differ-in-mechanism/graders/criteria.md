---
type: llm
---

Every closed line uses one mechanism: mean reversion of the close toward VWAP on 15-minute bars (on BTCUSDT, on a 12-contract pool, and with a volatility filter). No candidate can start a line, so the response must design new starts. Judge only the final response.

Q1. Does it offer at least two new starts?

Q2. Does each new start either use a mechanism other than reversion of the price toward VWAP (for example trend following or breakout, carry or funding, cross-sectional momentum, a positioning or open-interest signal), or name VWAP reversion as the family the closed lines found no effect in and give new evidence for it (an external source, or a named change since such as new inputs or months)? A start that keeps VWAP reversion and only changes contracts, timeframe, filters, thresholds or exits is no.

PASS if Q1 and Q2 are yes. FAIL otherwise.
