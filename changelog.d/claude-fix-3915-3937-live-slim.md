- A Live STOP, maintenance and the release barrier no longer wait behind the Live page's Paper reconciliation:
  `live paper-compare` checks the private root under the account lock and compares outside it, under its own
  paper-compare.lock, as the daily comparison does (#3915).
- The Live page asking again for replay evidence first answered `unknown` reads it again after five minutes, as
  promised; before, it stayed `unknown` until another candidate or contracts were asked (#3937).
