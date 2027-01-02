"""One reading of the native reports inside the image and on the host: their CSV rows and decimals, an order's state
from its events (Replayed), and the one display line of refusal reasons that the runner and the auditor both print."""

from __future__ import annotations

import csv
import re
from collections import Counter
from collections.abc import Iterable
from decimal import Decimal


# Nautilus serializes a position's complete events and funding adjustments into single cells.
# Keep the existing ledger acceptance range for every reader, including fresh stage processes.
FIELD_SIZE_LIMIT = 2**31 - 1
REASON_CHARS, REASONS_SHOWN = 120, 5  # refusal_reasons: a display line, not a record
# An order ID or a number inside a reason: masked, so one kind of refusal counts once
VARYING = re.compile(r"\b[0-9a-f]{8}(?:-[0-9a-f]{4,12})+\b|\b\d+(?:\.\d+)?\b")
TERMINAL = {"FILLED", "CANCELED", "EXPIRED", "DENIED", "REJECTED"}
ENDING_EVENTS = {"OrderCanceled": "CANCELED", "OrderExpired": "EXPIRED",
                 "OrderDenied": "DENIED", "OrderRejected": "REJECTED"}
# Native status after an order event (Replayed.apply).
STATUS_EVENTS = {"OrderSubmitted": "SUBMITTED", "OrderAccepted": "ACCEPTED", "OrderTriggered": "TRIGGERED",
                 "OrderEmulated": "EMULATED", "OrderReleased": "RELEASED", **ENDING_EVENTS}
PENDING_EVENTS = {"OrderPendingUpdate", "OrderPendingCancel"}
ANSWER_EVENTS = {"OrderUpdated": PENDING_EVENTS, "OrderModifyRejected": {"OrderPendingUpdate"},
                 "OrderCancelRejected": {"OrderPendingCancel"}}  # each with the pending requests it ends


def dict_reader(stream: Iterable[str]) -> csv.DictReader[str]:
    csv.field_size_limit(FIELD_SIZE_LIMIT)
    return csv.DictReader(stream)


def refusal_reasons(events: Iterable[dict]) -> str:
    """engine.refusal_reasons: the distinct reasons of the native OrderDenied and OrderRejected events, each with its
    count, as one display line ("" when none). Order IDs and numbers in a reason are masked (VARYING), so one kind of
    refusal counts once."""
    counts: Counter[str] = Counter()
    for event in events:
        if event.get("type") in ("OrderDenied", "OrderRejected"):
            code = VARYING.sub("…", str(event.get("reason") or "no reason"))[:REASON_CHARS]
            counts[f"{'denied' if event['type'] == 'OrderDenied' else 'rejected'} {code}"] += 1
    shown = [f"{name} x{count}" for name, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))]
    if len(shown) > REASONS_SHOWN:
        shown[REASONS_SHOWN:] = [f"{len(shown) - REASONS_SHOWN} more"]
    return ", ".join(shown)


def decimal(value) -> Decimal:
    return Decimal(str(value))


def quantity(value: str) -> Decimal:
    result = decimal(value)
    if not result.is_finite() or result < 0:
        raise ValueError("native report quantity is negative or not finite")
    return result


class EventPayloadInvalid(ValueError):
    """EVENT_PAYLOAD_INVALID: the order event history cannot be replayed (an unknown event type, a non-positive quantity,
    an invalid side or an order without its initialization); engine.protection records it as REPORT_PAYLOAD_INVALID."""

    def __init__(self, detail: str):
        super().__init__(f"EVENT_PAYLOAD_INVALID: {detail}")


def _positive(value: str, what: str) -> Decimal:
    if (result := quantity(value)) <= 0:
        raise EventPayloadInvalid(f"{what} {value} is not positive")
    return result


class Replayed:
    """One order's native state rebuilt from its event history, by the rules of the native order itself: `apply` each
    event in turn. A request to update or cancel it is pending beside its status, and a fill after its end leaves it ended."""

    def __init__(self, first: dict):
        if first["type"] != "OrderInitialized":
            raise EventPayloadInvalid(f"{first['client_order_id']} has a {first['type']} before its initialization")
        if first["order_side"] not in ("BUY", "SELL"):
            raise EventPayloadInvalid(f"{first['client_order_id']} has side {first['order_side']!r}")
        self.identity, self.scope = first["client_order_id"], (first["strategy_id"], first["instrument_id"])
        self.side, self.type, self.reduce_only = first["order_side"], first["order_type"], first["reduce_only"] is True
        self.quantity, self.filled = _positive(first["quantity"], f"{self.identity} quantity"), Decimal(0)
        self.status, self.pending = "INITIALIZED", None  # the request to update or cancel it, which leaves its status as it was

    @property
    def leaves(self) -> Decimal:
        return self.quantity - self.filled

    @property
    def works(self) -> bool:
        """Submitted, not ended, and with a quantity left, a filled one raised since included; a request alone ends nothing."""
        return self.status not in {"INITIALIZED", *ENDING_EVENTS.values()} and self.leaves > 0

    def apply(self, event: dict) -> None:
        kind = event["type"]
        if kind in PENDING_EVENTS:
            self.pending = kind
        elif kind in ANSWER_EVENTS:
            if self.pending in ANSWER_EVENTS[kind]:
                self.pending = None
            if event.get("quantity") is not None:
                self.quantity = _positive(event["quantity"], f"{self.identity} quantity")
        elif kind == "OrderFilled":
            if event["order_side"] not in ("BUY", "SELL"):
                raise EventPayloadInvalid(f"a fill of {self.identity} has side {event['order_side']!r}")
            self.filled += _positive(event["last_qty"], f"a fill of {self.identity}")
            if self.leaves <= 0:
                self.status, self.pending = "FILLED", None
            elif self.status not in TERMINAL:  # a fill that comes after the end leaves the rest ended
                self.status = "PARTIALLY_FILLED"
        elif kind in STATUS_EVENTS:
            # As the native order: an expiry leaves a filled one filled, and a second submission leaves a request pending.
            # Any other submission with one pending has the order work: no native history holds it, so the checks see it open.
            if self.status != "FILLED" and not (kind == "OrderSubmitted" and self.pending and self.status not in {"INITIALIZED", *TERMINAL}):
                self.status, self.pending = STATUS_EVENTS[kind], None
        else:
            raise EventPayloadInvalid(f"unknown native order event type {kind}")
