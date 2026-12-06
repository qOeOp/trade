- Picking another contract of a running Paper run draws its candles within about half a second instead of after a
  read of the whole journal (about 12 s on a two-day 209-contract pool run). The Paper daemon now notes where each
  contract's bars sit in the journal as it follows it (about 6 MB for 775,000 bars), and a contract switch reads
  that contract's bars by those places and the rest of the journal only from the page's last mark on (#4662).
