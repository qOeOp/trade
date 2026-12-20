"""The closing rule's fixed gates (`report.closing_rule`; docs/plans/sharpe-closing-rule-20261220.zh.md, owner
2026-12-20: 「选 0.5，批准设计」).

The product sets every threshold; the user gives no research target. Development passes on its deflated Sharpe at
the line's effective trial count (report.testing.deflated_range), each whole veto year on its compound annual return,
the holdout on its deflated Sharpe with the earlier searches of its window counted (report.history). A deflated
Sharpe that cannot be computed decides nothing: the gate is undecided (None), neither passed nor failed. Annual
return, MARK drawdown and the worst day are readings only. Changing a threshold, the veto-year rule or the undefined
case is a selection-rule change (AGENTS.md: a preregistered experiment, and the owner's authority).
"""

from __future__ import annotations

from datetime import datetime


DEVELOPMENT_DEFLATED_SHARPE = 0.5  # θ_D: more likely than not that the true development Sharpe is positive
HOLDOUT_DEFLATED_SHARPE = 0.5  # θ_H, the owner's choice
VETO_YEAR_RETURN = 0.0  # every whole veto year's compound annual return at least this
# A line opened before the rule was researched under the user's targets: its verdicts are re-read under this rule
# for display and decide nothing (the design's 3: no re-opening, no recommendation, no Live admission).
RULE_FROM = datetime(2026, 12, 20)


def development(deflated_sharpe: float | None) -> bool | None:
    """Each gate: whether its reading reaches the threshold; None (undecided) without the reading."""
    return None if deflated_sharpe is None else deflated_sharpe >= DEVELOPMENT_DEFLATED_SHARPE


def holdout(deflated_sharpe: float | None) -> bool | None:
    return None if deflated_sharpe is None else deflated_sharpe >= HOLDOUT_DEFLATED_SHARPE


def veto_year(annual_return: float | None) -> bool | None:
    return None if annual_return is None else annual_return >= VETO_YEAR_RETURN


def reread(line_created_at: datetime) -> bool:
    """Whether a line's verdicts are a display-only re-read: it was opened before the rule."""
    return line_created_at < RULE_FROM
