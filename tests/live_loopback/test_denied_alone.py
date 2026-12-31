"""An entry whose own account read meets a smaller position, an incomplete answer or a fallen equity is denied alone, and
one that meets a larger position still ends the run, on the loopback venue (#6816; the owner, 2026-12-31)."""

import unittest

from nautilus_trader.adapters.binance import decode_binance_futures_client_order_id as decoded

from tests.live_loopback.harness import SYMBOL, TERMS, Loopback

OTHER = "ETHUSDT"

def held(amount):
    """Binance's position on the first contract, whatever the run's records say."""
    def change(path, body):
        if path == "/fapi/v3/positionRisk":
            for row in body:
                if (row["symbol"], row["positionSide"]) == (SYMBOL, "LONG"):
                    row["positionAmt"] = amount
        return body
    return change


def usdt(**fields):
    def change(path, body):
        if path in ("/fapi/v2/account", "/fapi/v3/account"):
            body["assets"] = [{**row, **fields} if row["asset"] == "USDT" else row for row in body["assets"]]
        return body
    return change


def cut(path, body):
    """An error object with HTTP 200, in place of the open orders."""
    return {"code": -1000, "msg": "unknown"} if path == "/fapi/v1/openOrders" else body


class DeniedAloneTests(unittest.TestCase):
    def test_each_denies_only_its_entry_and_binance_holding_more_ends_the_run(self):
        """One run holds a contract with its stop and enters on another while Binance answers wrongly, once for each cause."""
        with Loopback(wallet="52", symbols=(SYMBOL, OTHER), compare_seconds=600) as run:
            run.start()
            run.enter()
            answer, change = run.venue.answer, None

            def answered(method, path, params):
                status, body = answer(method, path, params)
                return status, change(path, body) if change and method == "GET" and status == 200 else body

            run.venue.answer = answered
            for number, (wrong, detail) in enumerate((
                    (cut, "entry_account_incomplete"),
                    (usdt(unrealizedProfit="-3"), "entry_equity_fell"),  # 152.2 USDT: within 3 x 52, past 3 x 49
                    (held("0.001"), "entry_position_smaller"))):
                change = wrong
                run.venue.bar(OTHER, TERMS["price"], volume=2)
                run.wait(lambda number=number: run.named("stopping") or len(run.named("entry_denied")) > number, 120, detail)
                self.assertEqual(run.named("stopping"), [])
                row = run.named("entry_denied")[number]
                self.assertEqual(row["detail"], detail)
                self.assertNotIn(row["client_order_id"], [decoded(sent) for sent in run.venue.submitted])
                self.assertEqual(run.log().count(f"probe denied {row['client_order_id']} "), 1)
                self.assertEqual((str(run.venue.position(SYMBOL, "LONG")), [algo.symbol for algo in run.venue.open_algos()]),
                                 ("0.002", [SYMBOL]))
            self.assertEqual([row["reason"] for row in run.named("entries_closed")], ["unverified"])
            change = None  # the two agree again
            run.wait_event("entries_opened", 200)
            change = held("0.003")
            run.venue.bar(OTHER, TERMS["price"], volume=2)
            run.wait_event("stopping", 120, reason="entry_admission_failed")
            self.assertEqual(run.named("entry_refused")[0]["code"], "LIVE_CONNECTION_UNVERIFIED")
            change = None
            self.assertNotEqual(run.wait_exit(200), 0)
            self.assertEqual((run.venue.position(SYMBOL, "LONG"), run.venue.position(OTHER, "LONG")), (0, 0))


if __name__ == "__main__":
    unittest.main()
