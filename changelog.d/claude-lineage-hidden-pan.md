- The lineage canvas pans at once instead of animating while its page is hidden. An animated pan of a hidden (zero-size)
  canvas became NaN, so reloading on the Runs, Market or History page, or a focus request from those pages after the
  canvas had been shown, logged SVG errors from the trial ruler (#4261).
