- Switching a running Paper run's chart to another contract shows its bars within about a second. The resumed
  stream used to read the whole journal before sending anything: about 12 s on a two-day 209-contract pool run.
  The controller now checks the page's last line from the nearest journal mark first. It then sends the first batch
  in parts, as a whole stream does, and a read ends once the page has closed the stream. Before, switching through
  several contracts left one full journal read running per switch. A sealed run's contract switch is sent whole in
  parts, unannounced, as its capture has no marks to check the page's journal from (#4659).
