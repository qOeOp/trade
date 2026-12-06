- The IDE's market-import status no longer reports `IDE_UNREACHABLE` ("Market: no status" in the status bar) when
  the page's own server does not answer before the status was ever read, as on a page loaded during an IDE restart
  or a release switch-over, or on an IDE started without `--market-import`; it stays unknown, as the Agent, Market
  and Paper services do, until the server answers. A status already read still turns `IDE_UNREACHABLE`. The four
  services now derive their presence from one function.
