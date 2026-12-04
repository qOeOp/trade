- Live's listing names each environment's keys (`{"live": [], "demo": []}`) before Live's private root exists, as it
  does after; it used to send an empty list there, which the page reads as no environments at all (#4261).
