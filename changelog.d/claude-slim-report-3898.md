- Breaking (report): the validation report's single-series reading gives the headline's Sharpe ratio
  (`sharpe_365`, on daily simple returns) with its bootstrap interval, instead of a second Sharpe ratio on log
  returns (`sharpe_annualised`) that disagreed with the headline for the same run. `annual_return_interval` gives
  only the interval; its point is the headline's `annual_return`.
