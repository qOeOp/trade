- A quote import lets go of the month before's aggTrade file once it has read that month's last day; it used to
  keep the whole file mapped and resident beside the month's own while every day was derived. On synthetic
  3M-trade days the import's peak resident memory fell from 2.39 GiB to 1.85 GiB, the quotes unchanged (#4245).
