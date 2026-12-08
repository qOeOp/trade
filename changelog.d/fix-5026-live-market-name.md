- Live (fix): the daily comparison, the replay at a wallet and Live's Paper comparison hand the replay the named
  market profile Live's admission uses; without its name the replay's export raised `KeyError: 'name'`, so every
  daily comparison ended `failed` / `error` before its replay started (#5026).
