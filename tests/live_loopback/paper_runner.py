"""The product's Paper runner (engine.paper.main) with Binance's public origins pointed at the loopback fake venue.

`python -m tests.live_loopback.paper_runner --http ORIGIN --ws ORIGIN [--clock CLOCK] [--own-pace] [--fail METHOD PATH] -- <engine.paper arguments>`

Only destinations change, as in tests.live_loopback.runner, and the pace of the settlement's reads (engine.settlement,
engine.delisting), minutes apart on Binance: seconds here, unless `--own-pace`. `--clock`, `--fail`: as there.
"""
from __future__ import annotations

if __name__ == "__main__":
    from engine.signals import block
    block()  # as engine.paper does, before Nautilus starts any thread

import argparse
import sys
from unittest import mock
from urllib.parse import urlsplit

from tests.live_loopback import clock, redis_clock
from tests.live_loopback.runner import _PlainContext, end_with_the_test, failing


def main(argv: list[str]) -> int:
    end_with_the_test()
    parser = argparse.ArgumentParser()
    parser.add_argument("--http", required=True)
    parser.add_argument("--ws", required=True)
    parser.add_argument("--clock", default="")
    parser.add_argument("--own-pace", action="store_true")
    parser.add_argument("--fail", nargs=2)
    parser.add_argument("rest", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    clock.check(args.clock)
    from engine import delisting, kline_events, klines, paper, realtime, settlement
    from engine.config import Refusal
    native = realtime.BinanceDataClientConfig
    for patch in (
            mock.patch.object(realtime, "BinanceDataClientConfig", lambda *given, **terms: native(
                *given, **{**terms, "base_url_http": args.http, "base_url_ws": args.ws})),
            mock.patch.object(klines, "REST_BASE", args.http),
            mock.patch.object(kline_events, "HOST", urlsplit(args.http).hostname),
            mock.patch.object(kline_events, "PORT", urlsplit(args.http).port),
            mock.patch.object(kline_events.ssl, "create_default_context", _PlainContext),
            *(() if args.own_pace else (mock.patch.object(delisting, "POLL_SECONDS", 3), mock.patch.object(settlement, "QUIET_MS", 2_000),
                                        mock.patch.object(settlement, "RETRY_NS", 3 * 10**9))), *redis_clock.patches()):
        patch.start()
    if args.fail:
        failing(*args.fail).start()
    try:
        paper.main(args.rest[1:])
    except Refusal as refusal:
        print(f"refused {refusal.code}: {refusal}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
