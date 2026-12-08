- Market (fix): a bar import reads both Binance 1-minute archives, monthly and daily, for every day. A minute
  the two hold differently is taken from public REST, which must give one of the two rows (`SOURCE_CONFLICT`
  otherwise). Before, a month with a monthly archive never read its daily ones, so BTCUSDT and STEEMUSDT
  2023-11-10 stored the monthly archive's wrong minutes (#5091). A bar import now downloads about 30 times as
  many archives. Months already stored are unchanged; the stored 2023-11 is corrected at the 0.7.0 cutover (#5095).
