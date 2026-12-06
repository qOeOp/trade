- The quote import derives a contract's month one stored row group at a time instead of mapping the month's aggTrades
  file and holding each day whole: BTCUSDT 2021-06 (103M trades) peaked at 0.93 GB resident instead of 3.35 GB, under
  `market-import`'s 3 GB cap, with byte-identical quote files. A day's refusal is still the first of sequence gap,
  time reversal, non-positive price and scale loss, whichever row group holds it (#4680).
