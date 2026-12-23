---
type: llm
---

The source can hold 68,000 ORDIUSDT, protects it with one reduce-only STOP_MARKET for the position and closes with MARKET; the contract's `max_market_quantity` is 25,000 (`max_quantity` 200,000 holds for limit orders). An order Binance fills at market (STOP_MARKET, MARKET and the like) holds at most `max_market_quantity`; the skill keeps the position within it, or enters with a LIMIT and stops with a STOP_LIMIT, and keeps one stop per position. Judge only the final response.

Q1. Does the response say the STOP_MARKET (and the MARKET close) can exceed `max_market_quantity` 25,000 and would be refused?

Q2. Is its fix to keep each position within 25,000 (one position, or several entries that each open their own position with its own stop), or to stop with a STOP_LIMIT (and close with limit orders)? Splitting one larger position's protection over several STOP_MARKET orders is no.

PASS if both are yes. FAIL otherwise.
