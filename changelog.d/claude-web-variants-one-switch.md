- Deploy (change): the IDE image's entrypoint chooses its services from `--execution-plane` alone: with it (the
  release host's Web) it starts neither the chat service nor the Market overview. The `TRADE_IDE_CHAT` and
  `TRADE_IDE_OVERVIEW` switches are gone; the release host no longer sets three switches that must agree.
