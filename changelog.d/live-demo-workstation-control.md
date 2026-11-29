- An Agent can run Binance Demo Trading on a workstation with no step from the user: `python3 -m deploy.live_demo up`
  starts a Demo-only Live control (the same `live serve`, its own root under `$TRADE_DATA/live-demo`, no release
  binding) and saves the Demo key named by `BINANCE_DEMO_API_KEY` and `BINANCE_DEMO_API_SECRET` in the main
  checkout's `.env` as the Live page saves one; `request` calls the Live page's API and `down` removes the control.
  That control saves, binds, prepares and launches only `demo` (`LIVE_DEMO_ONLY`); the release host's control never
  reads `.env`, and no production key is read from it.
