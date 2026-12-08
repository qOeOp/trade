- Market (fix): a bar import finds a month's placeholder minutes first: minutes at which at least a fifth of the
  liquid contracts' LAST archives hold flat zero-volume rows, as on Binance incident days, where both archives agree
  and public REST holds the trades. Each contract flat at such a minute stores REST's row (#5096). A normal month asks
  REST nothing. Months already stored are rebuilt at the 0.7.0 cutover (#5095).
