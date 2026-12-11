"""One CSV parsing contract for native reports inside the image and on the host, and the one display line of their
refusal reasons that the runner and the auditor both print."""

from __future__ import annotations

import csv
import re
from collections import Counter
from collections.abc import Iterable


# Nautilus serializes a position's complete events and funding adjustments into single cells.
# Keep the existing ledger acceptance range for every reader, including fresh stage processes.
FIELD_SIZE_LIMIT = 2**31 - 1
REASON_CHARS, REASONS_SHOWN = 120, 5  # refusal_reasons: a display line, not a record
# An order ID or a number inside a reason: masked, so one kind of refusal counts once
VARYING = re.compile(r"\b[0-9a-f]{8}(?:-[0-9a-f]{4,12})+\b|\b\d+(?:\.\d+)?\b")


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
