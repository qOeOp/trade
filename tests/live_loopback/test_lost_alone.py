"""An entry Binance refuses for a cause of its own, and one the account is too small for, are lost alone, while another contract's
position keeps its stop; an unknown refusal still ends the run, on the loopback venue (#6933; the owner, 2027-01-02)."""

import unittest

from tests.live_loopback.harness import TERMS, Loopback
from tests.live_loopback.probe_source import SOURCE

REFUSED = {-4016: "entry_price_outside_band", -4024: "entry_price_outside_band", -4131: "entry_counterparty_outside_band",
           -2027: "entry_over_position_limit", -4164: "entry_under_minimum"}
SYMBOLS = tuple(f"C{number}USDT" for number in range(9))
SHORT = 10  # a command of its own: enter short, as only a sell's limit price can be too low
SELLING = SOURCE.replace("if code in (2, 4, 6, 7, 8):", f"if code in (2, 4, 6, 7, 8, {SHORT}):").replace(
    'if code == 7 else Decimal("1.001")', f'if code == 7 else Decimal("0.999") if code == {SHORT} else Decimal("1.001")').replace(
    "limit(self.iid, OrderSide.BUY,", f"limit(self.iid, OrderSide.SELL if code == {SHORT} else OrderSide.BUY,")


class LostAloneTests(unittest.TestCase):
    def test_only_the_entry_is_lost_and_an_unknown_code_ends_the_run(self):
        with Loopback(wallet="5000", symbols=SYMBOLS, source=SELLING) as run:
            codes, sides, small, answer = {}, {}, set(), run.venue.answer

            def answered(method, path, params):
                if method == "POST" and path.endswith("/order") and (code := codes.pop(params.get("symbol"), None)):
                    sides[code] = params["side"]
                    return 400, {"code": code, "msg": "refused"}
                status, body = answer(method, path, params)
                if "wallet" in small and path.endswith("/account"):  # 84% of the first wallet, and equity 94% of it
                    body = {**body, "assets": [{**row, "walletBalance": "4200", "unrealizedProfit": "500"} if row["asset"] == "USDT" else row
                                               for row in body["assets"]]}
                if "minimum" in small and path.endswith("/premiumIndex"):  # its smallest order, 0.001, is 20,000 USDT
                    body = [{**row, "markPrice": "20000000"} if row["symbol"] == SYMBOLS[7] else row for row in body]
                return status, body
            run.start()
            run.ready()
            run.venue.answer = answered
            run.venue.bar(SYMBOLS[0], TERMS["price"], volume=2)
            run.wait(lambda: run.venue.open_algos(), 120, "a position with its stop")
            [stop] = run.venue.open_algos()

            def lost(symbol, detail, command=2):
                before = len(run.named("entry_denied"))
                run.venue.bar(symbol, TERMS["price"], volume=command)
                run.wait(lambda: run.named("stopping") or len(run.named("entry_denied")) > before, 120, detail)
                self.assertEqual(run.named("stopping"), [])
                row = run.named("entry_denied")[-1]
                self.assertEqual(row["detail"], detail)
                self.assertEqual([algo.algo_id for algo in run.venue.open_algos()], [stop.algo_id])
                self.assertEqual([symbol for symbol in SYMBOLS if run.venue.position(symbol, "LONG") or run.venue.position(symbol, "SHORT")], [SYMBOLS[0]])
                return row.get("reason")
            for symbol, (code, detail) in zip(SYMBOLS[1:6], REFUSED.items(), strict=True):
                codes[symbol] = code
                self.assertIn(str(code), lost(symbol, detail, SHORT if code == -4024 else 2))
            self.assertEqual(sides, {code: "SELL" if code == -4024 else "BUY" for code in REFUSED})
            for cause, symbol, detail in (("wallet", SYMBOLS[6], "entry_wallet_low"), ("minimum", SYMBOLS[7], "entry_minimum_too_large")):
                small.add(cause)
                lost(symbol, detail)
                small.clear()
            run.venue.bar(SYMBOLS[6], TERMS["price"], volume=2)  # covered again
            run.wait(lambda: run.named("stopping") or len(run.venue.open_algos()) == 2, 120, "the next entry, with its stop")
            codes[SYMBOLS[8]] = -4061  # not one of them
            run.venue.bar(SYMBOLS[8], TERMS["price"], volume=2)
            run.wait_event("stopping", 120, reason="native_order_failure")
            run.wait_exit(200)
            self.assertEqual([run.venue.position(symbol, "LONG") for symbol in SYMBOLS], [0] * len(SYMBOLS))


if __name__ == "__main__":
    unittest.main()
