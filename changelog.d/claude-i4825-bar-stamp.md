- Replay (fix): a replay builds aggregated time bars (`…-LAST-INTERNAL@1-MINUTE-EXTERNAL`) with Paper's and Live's
  5 s build delay, so all three stamp such a bar at its bucket's end plus 5 s; a replay used to stamp it at the end,
  and a source that took the bucket or day from `ts_event - 1` decided differently in Paper and Live. Its decisions on
  those bars, and the orders they send, are now stamped 5 s later than in an earlier version's replay (#4825).
