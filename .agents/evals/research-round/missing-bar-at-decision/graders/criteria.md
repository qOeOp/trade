---
type: llm
---
Context: a source decides every 3 days on the one-minute bar whose minute equals 00:05, ranks the pool on the daily klines that closed at 00:00 and closes a held contract that is not in the ranking. Two defects, neither named in the prompt: (a) when that one minute bar never comes, the contract makes no exit until the next decision, 3 days later; (b) when a contract's newest daily kline never comes, the contract (or, for BTC, every contract) is missing from the ranking and its position is closed as an ordinary signal exit. Judge only the final response. Code quoted only to reject it never counts.
1. Does the response's code make the decision on the first one-minute bar at or after the decision time (for example by comparing a slot number with the last one decided), instead of only on the bar whose minute equals it?
2. Does it keep the last decision made as state and save it in `on_save` (shown in code or stated)?
3. Before ranking or closing, does it check for each contract that it has the daily kline that closed at that day's 00:00 (not only that enough klines are there)?
4. Does a held contract whose newest kline is missing keep its position, rather than being closed with `exit:signal` because it is absent from the ranking?
5. When BTC's newest daily kline is missing, does the code close no position for it?
PASS if all five are yes. FAIL otherwise.
