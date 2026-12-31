"""A Live runner's operations, the events that end its run, the terminal stop it began (read from its journal) and
the drawdown brake's ceiling (the runner and the control read them alike; no native import)."""
from __future__ import annotations

from decimal import Decimal

# The reasons of a trading start's stops that leave the run to start again as itself.
PASSING = frozenset({"interrupted", "rewarming"})
# The reasons a run stops for without having failed; any other fails it (engine.live_session.Session.begin_stop), also
# when a later start finishes the stop. live/README.md, "Why a run stops", lists every reason.
UNFAILED = PASSING | {"requested", "duration", "drawdown", "source_shutdown", "venue_flat", "held_flat"}
# The Live drawdown ceiling: a run's drawdown brake (engine.live_brake) may be tighter, never looser.
BRAKE_MAX = Decimal("0.15")
MODES = ("preflight", "run", "reconcile")  # a runner's operations (engine.live --mode)
# The runner's events after which the run is over; a run whose latest start ended in none of them (interrupted, held
# until flat, or killed without a word), with no stop asked for and whose runner did not end by itself in failure,
# starts again as itself, keeping its slot, positions and exchange stops.
ENDED_EVENTS = frozenset({"clean_stop", "reconciled_flat", "venue_flat", "reconcile_stopped", "unresolved"})
STOP_EVENTS = frozenset({"preflight", "resuming", "stopping", "close_refused", "close_unneeded"})  # the rows begun_stop and first_stop read


def begun_stop(rows: list[dict]) -> str | None:
    """The reason of the first stop that was to end the run, journalled by a start that trades; None when there is none.
    A held start's stop closes nothing and begins no such stop. A refused close that was not judged (engine.live_refused) when the
    start stopped or was killed is one, as any refused order."""
    trading, refused = False, set()
    for row in rows:
        event = row.get("event")
        if event == "close_refused":
            refused.add(row.get("client_order_id"))
        elif event == "close_unneeded":
            refused.discard(row.get("client_order_id"))
        elif event == "preflight":
            trading = row.get("mode") == "run"
        elif event == "resuming":
            trading = not row.get("held")
        elif event == "stopping" and trading and row.get("reason") not in PASSING:
            return "native_order_failure" if refused else str(row.get("reason"))
    return "native_order_failure" if refused else None


def first_stop(rows: list[dict]) -> str | None:
    """The reason of the first stop; a later reconcile writes its own, and an end the run started again after is none,
    nor is one to warm up again (engine.live_connection.rewarm), nor an interruption a stop that ends the run superseded
    (engine.live_session.Session.observe_stop_intent)."""
    reason = None
    for row in rows:
        if row.get("event") == "resuming" and reason in PASSING | {"held_flat"}:
            reason = None
        elif row.get("event") == "stopping" and reason in (None, "interrupted") and row.get("reason") != "rewarming":
            reason = row.get("reason")
    return reason
