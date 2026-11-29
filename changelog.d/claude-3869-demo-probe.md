- A workstation's Demo-only Live control can ask Binance Demo Trading which order rules it applies to reduce-only
  exits above a contract's market cap (#3869): `python3 -m deploy.live_demo probe <symbol> <quantity>` (`live
  demo-probe`) places a fixed list of orders of at most 100 USDT each with the control's selected Demo key (a limit
  entry above the cap, a reduce-only MARKET close, a reduce-only STOP_MARKET and then a TRAILING_STOP_MARKET of the whole position, a reduce-only limit
  close of what is left) and prints each request and Binance's answer at placement and at trigger. It refuses any
  environment but `demo` (`LIVE_DEMO_ONLY`), runs no strategy and writes nothing to a ledger or the control's root.
