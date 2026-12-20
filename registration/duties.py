"""The measure catalogue (`registration.measure_catalogue`) and the duties a change touches (`header_changes`).

A strategy file's header takes a stance on each of the 27 duties (`ledger.strategies.DUTIES`). The duties a derived
registration's one change touches are the header lines its grid candidates edit (`header_changes`); registration stores
them as the body's `changed_duties` (`changed_duties`). Its predictions name the direction of a measure on a fixed
attribution slice, or that the change leaves the run unchanged (`UNCHANGED`). The catalogue is shared by registration
checks and both reports, so a prediction can only name what the reports measure (`check_prediction`, `check_slices`).
"""

from __future__ import annotations

from collections.abc import Mapping

from ledger.strategies import DUTIES, header_lines, name
from shared.refusals import refuse


# The profit bridge's measures, in the order report.profit gives them.
PROFIT_BRIDGE = ("price", "fee", "funding", "open_mark", "account")
# Slices in report order, each with its measures and the duties whose rule it can measure: every duty has
# at least one. These links locate policies to investigate; they do not identify a cause or constrain the
# choice of a hypothesis or of the measure a prediction names. Registration and both reports share the
# measure catalogue.
_SLICES = (
    ("profit_bridge", "Profit bridge", ("B1", "E4", "G1", "H1", "H3"), PROFIT_BRIDGE),
    ("capital_scaled", "Scale and position timing", ("A3", "B1", "E1", "E3", "E4", "F1", "F2", "G3", "H2"),
     ("mean_notional", "unit_return", "level_term", "timing_term", "up_month_notional", "down_month_notional",
      "return_over_drawdown")),
    ("fee_stress", "Fee stress", ("B2", "C2", "G1"), ("breakeven_fee_multiple", "daily_turnover")),
    ("by_instrument", "Instruments and sides", ("A1", "A2", "D1", "H3"),
     ("top5_abs_share", "net_without_top_instrument", "one_side_instruments", "long_net", "short_net")),
    ("market_exposure", "Market exposure", ("D1", "D2", "E2", "H2"), ("beta_basket", "alpha_basket", "beta_btc", "alpha_btc")),
    ("by_period", "Periods", ("A3", "B3"), ("months_won_share", "residual_after_top5_days", "sharpe_lo")),
    ("by_regime", "Volatility regimes", ("A3", "D2"),
     ("high_vol_days", "high_vol_mean_log", "high_vol_log_sum", "low_vol_days", "low_vol_mean_log",
      "low_vol_log_sum")),
    ("trade_structure", "Trade structure", ("A3", "B1", "B2", "B3", "C1", "C2", "F1", "F2", "F3", "F4", "F5", "I1", "I2"),
     ("cycles", "win_rate", "avg_win", "avg_loss", "expectancy", "median_holding_hours", "top_exit_share")),
    ("entry_orders", "Entry orders", ("C1", "G1", "G2"), ("entry_orders", "entry_filled_share")),
    ("trade_pairs", "Trade pairs", ("A3", "B1", "C1", "C2", "G1", "G2"),
     ("matched_share", "matched_net_share", "removed_net", "added_net", "matched_delta_net", "win_to_loss",
      "loss_to_win", "median_entry_shift_minutes")),
    ("drawdown", "Drawdown", ("A3", "E1", "E2", "E3", "E4", "F2", "F3", "H2", "I2"),
     ("max_drawdown", "drawdown_days", "top_instrument_share_in_drawdown")),
)

# The direction of a prediction that the change preserves behavior: the candidate's position cycles equal the
# control's (report.attribution.predictions). It names no slice or measure, and the whole prediction is then this.
UNCHANGED = "unchanged"


def measure_catalogue() -> dict:
    """{slices: [{id, title, duties, measures}]}: the fixed catalogue, a new copy on every call."""
    return {"slices": [{"id": slice_id, "title": title, "duties": list(duties), "measures": list(measures)}
                       for slice_id, title, duties, measures in _SLICES]}


def slice_measures() -> dict[str, frozenset[str]]:
    """Measures by slice ID."""
    return {item["id"]: frozenset(item["measures"]) for item in measure_catalogue()["slices"]}


def header_changes(parent: bytes, child: bytes) -> list[str]:
    """The duty IDs whose header line differs between two published sources (added or removed counts), sorted."""
    old, new = header_lines(parent), header_lines(child)
    return sorted(duty for duty in DUTIES if old.get(duty) != new.get(duty))


def changed_duties(parent: dict | None, sources: Mapping[str, bytes]) -> list[str]:
    """A registration's changed duties: none for a root; for a derived one the duty lines its grid candidates' headers
    change from their parent's, the same lines in each (one change). Whether none may change is the predictions' to
    say (`check_prediction`)."""
    if parent is None:
        return []
    found = {ref: header_changes(parent["source"], source) for ref, source in sorted(sources.items())}
    edits = {tuple(lines) for lines in found.values()}
    if len(edits) > 1:
        raise refuse("DUTY_HEADER_MISMATCH", f"the grid candidates change different header lines from {name(parent)}: "
                     + "; ".join(f"{ref} {', '.join(lines) or 'none'}" for ref, lines in found.items()),
                     missing=tuple(found), expected="the same duty lines in every grid candidate")
    return list(next(iter(edits), ()))


def as_derived(body: Mapping) -> dict:
    """A body with its changed duties as registration derives them, sorted once: bodies stored before they were derived
    list them in their writer's order."""
    return {**body, "changed_duties": sorted(set(body.get("changed_duties", ())))}


def check_prediction(body: Mapping, root: bool) -> None:
    """Every prediction names a duty and a catalogue slice and measure, except that one saying the run is unchanged
    names neither slice nor measure and may name no duty (null); a derived registration writes at least one, and
    changes at least one duty line (`changed_duties`) unless every prediction says its run is unchanged."""
    catalogue = slice_measures()
    every = frozenset().union(*catalogue.values())
    mechanism = body["prediction"]["mechanism"]
    unchanged = [item["direction"] == UNCHANGED for item in mechanism]
    if not root and body.get("changed_duties") == [] and not (mechanism and all(unchanged)):
        raise refuse("DUTY_HEADER_MISMATCH", "the grid candidates change no duty's header line from their parent",
                     missing=("grid",), expected="the header lines of the duties the one change touches, or every "
                                                  f"prediction {UNCHANGED}")
    if not root and not mechanism:
        raise refuse("PREDICTION_INVALID", "a derived registration predicts nothing", missing=("prediction.mechanism",),
                     expected="at least one prediction")
    if any(unchanged) and not all(unchanged):
        raise refuse("PREDICTION_INVALID", f"a prediction that the change leaves the run {UNCHANGED} cannot also "
                                           "predict a direction", missing=("prediction.mechanism",),
                     expected=f"every item {UNCHANGED}, or none")
    for index, item in enumerate(mechanism):
        where = f"prediction.mechanism[{index}]"
        if item["duty"] not in DUTIES and not (item["duty"] is None and item["direction"] == UNCHANGED):
            raise refuse("PREDICTION_INVALID", f"{where} names unknown duty {item['duty']}", missing=(where,),
                         expected=f"a duty ID A1 to I2, or null for an item {UNCHANGED}")
        if item["direction"] == UNCHANGED:
            if root or item["slice"] is not None or item["measure"] is not None or not item["reason"].strip():
                raise refuse("PREDICTION_INVALID", f"{where} predicts {UNCHANGED}: a derived registration's item with "
                                                   "slice and measure null and a reason", missing=(where,),
                             expected="slice null, measure null, a reason saying why fills cannot change")
        elif item["slice"] is None:
            if not item["reason"].strip():
                raise refuse("PREDICTION_INVALID", f"{where} has no slice and no reason", missing=(where,))
            if item["measure"] is not None and item["measure"] not in every:
                raise refuse("PREDICTION_INVALID", f"{where} names measure {item['measure']} outside the catalogue",
                             missing=(where,), expected="null or a catalogue measure: " + ", ".join(sorted(every)))
        elif item["slice"] not in catalogue:
            raise refuse("PREDICTION_INVALID", f"{where} names slice {item['slice']}, which is not in the measure "
                                               "catalogue", missing=(where,),
                         expected="null or a catalogue slice: " + ", ".join(sorted(catalogue)))
        elif item["measure"] not in catalogue[item["slice"]]:
            raise refuse("PREDICTION_INVALID", f"{where} names {item['slice']}/{item['measure']}, which is not in the "
                                               "measure catalogue", missing=(where,),
                         expected=f"a measure of {item['slice']}: " + ", ".join(sorted(catalogue[item["slice"]])))


def check_slices(body: Mapping) -> None:
    """A prediction without a slice names no measure and a duty no catalogue slice measures. Checked when a
    registration is written, not when a stored one is bound again."""
    measured: dict[str, list[str]] = {}
    for item in measure_catalogue()["slices"]:
        for duty in item["duties"]:
            measured.setdefault(duty, []).append(item["id"])
    for index, item in enumerate(body["prediction"]["mechanism"]):
        where = f"prediction.mechanism[{index}]"
        if item["slice"] is not None or item["direction"] == UNCHANGED:
            continue
        if item["measure"] is not None:
            raise refuse("PREDICTION_INVALID", f"{where} names measure {item['measure']} without its slice",
                         missing=(where,), expected="the catalogue slice that holds the measure")
        if item["duty"] in measured:
            raise refuse("PREDICTION_INVALID", f"{where} has no slice, but catalogue slices measure duty "
                                               f"{item['duty']}", missing=(where,),
                         expected=f"a slice that measures {item['duty']}: " + ", ".join(measured[item["duty"]]))
