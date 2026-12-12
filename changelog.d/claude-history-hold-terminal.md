- Research (fix): `line close` accepts a segment held on a shared input failure when nothing can lift the hold: it
  exports the segment again at the line's market day, and both failing runs of the holding pair stand on the same
  export, image and configuration their reruns would have, so `line history` only skips them. Such segments are
  listed under `held` in the result; any other segment without a history run still refuses `HISTORY_INCOMPLETE`.
  A later market day never lifted such a hold, since a past window's export is identified by its content (#5297).
