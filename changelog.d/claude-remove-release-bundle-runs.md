- Breaking: the release-bundle run mode of 0.6.10 is removed; the product runs only from its Git checkout. The upgrade
  drops `TRADE_RELEASE_COMMIT` and `TRADE_RELEASE_RUNTIME`: a root without `.git` is refused `STALE_CHECKOUT` again
  whatever they say, research and validation gates always check the checkout against `origin/main`, the default
  runtime is always the main tag, and the research build checks always read origin's history.
