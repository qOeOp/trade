"""market-import's healthcheck (compose's market-import service), over the status file market.follow writes."""

from __future__ import annotations

from datetime import UTC, datetime
import json
from pathlib import Path

from market.follow import STALE, default_status

def check(path: Path | None = None, now: datetime | None = None, out=print) -> int:
    """The healthcheck: 0 when the latest status is fresh, nothing is stopped, lagging or unknown (skipped months are
    not), nor is a scope file unreadable. A status is fresh while it is younger than STALE, or while the round that
    started after it (running_since) is; a round running longer is stuck. When unhealthy it prints why on one line,
    which Docker keeps in the container's health log."""
    try:
        status = json.loads((path or default_status()).read_text(encoding="utf-8"))
        now = now or datetime.now(UTC)
        age = now - datetime.fromisoformat(status["at"])
        # follow() marks a round in progress (running_since) and writes a status without it when the round ends
        running = status.get("running_since")
        running_for = None if running is None else now - datetime.fromisoformat(running)
        failing = [f"{kind}/{scope} {entry['state']}" + (f" ({entry['refusal']['code']})" if isinstance(
                       entry.get("refusal"), dict) and isinstance(entry["refusal"].get("code"), str) else "")
                   for kind, entries in status.get("kinds", {}).items() for scope, entry in entries.items()
                   if entry["state"] not in ("caught_up", "waiting")]
        failing += [f"the scope file is unreadable ({status['scope_refusal']['code']})"] if "scope_refusal" in status else []
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        out(f"status unreadable ({type(exc).__name__})")
        return 1
    if running_for is not None and running_for > STALE:
        out(f"a round running since {running} is stuck")
        return 1
    if age > STALE and running_for is None:
        out(f"status is {age.total_seconds() / 3600:.1f} h old")
        return 1
    if failing:
        out("; ".join(failing[:5]) + (f"; {len(failing) - 5} more" if len(failing) > 5 else ""))
        return 1
    return 0
