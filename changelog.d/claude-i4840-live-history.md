- The Live page's closing history test read (`GET /api/live/candidates/<id>/<rev>/history`) runs in a `live
  web-command` child (action `history`) that marks itself first for the kernel's OOM killer, one at a time, instead
  of in the `live serve` control: a heavy read no longer OOM-kills the 768 MiB Live controller and its maintenance,
  notification and comparison threads (#4840).
