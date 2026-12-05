- The phone view no longer asks the service for a research graph it never draws: it holds no `/api/view` or
  `/api/events`, so a phone open (a Telegram run link included) no longer starts a graph draw that desktop pages wait
  behind. Its line index follows the head its readings name; `/api/lines`, `/api/history` and `/api/readings` read the
  head themselves when no live page keeps it fresh, without drawing (#4126).
