// What the view model's states mean on the page: labels, hints and which colour role each takes.
// Colour roles are named, never valued, here (theme/roles.ts maps them).
import type { Prediction, Role } from "./types";

// `short` is the label inside a version's reading badge when it has no readings to show.
export const ROLE: Record<Role, { label: string; short: string; hint: string }> = {
  recommended: { label: "Recommended", short: "Recommended", hint: "The version the latest recommendation judgment recommends" },
  superseded: { label: "Superseded", short: "Superseded", hint: "Has economic evidence, but the latest recommendation judgment does not recommend it" },
  masked: { label: "Ineligible", short: "Ineligible", hint: "Its runs no longer carry economic evidence (a failed source review or the like)" },
  interrupted: { label: "Replay ended without a run", short: "Interrupted", hint: "Its latest research replay was interrupted or failed on the host; no evidence, retryable" },
  precheck_failed: { label: "Precheck or review failed", short: "Failed", hint: "No research run; its review failed" },
  unrun: { label: "Not replayed", short: "Not run", hint: "No research run" },
};

export const PREDICTION: Record<Prediction, { label: string; tone: "meets" | "misses" | "fg-muted" | "fg-faint" }> = {
  held: { label: "Predictions held", tone: "meets" },
  failed: { label: "Predictions failed", tone: "misses" },
  mixed: { label: "Predictions partly held", tone: "fg-muted" },
  none: { label: "Predictions not judged", tone: "fg-faint" },
};

export type Reading = { annual_return: number | null; max_drawdown: number | null };

/** The closing rule's development gate of a version's research run (`research multiple-testing`'s development_passes:
 *  its deflated Sharpe at the line's effective trials at least 0.5): true passes, false fails, null undecided (that
 *  deflated Sharpe cannot be computed), undefined not read. Annual return and drawdown are readings only. */
export type Gate = boolean | null | undefined;
export const gateWords = (gate: Gate): string | null => gate === true ? "This run passes the development gate (deflated Sharpe ≥ 0.5)"
  : gate === false ? "This run fails the development gate (deflated Sharpe < 0.5)" : gate === null ? "Development gate undecided: no deflated Sharpe" : null;

export const PURPOSE: Record<string, string> = { research: "Research", precheck: "Precheck", explore: "Explore", history: "History" };
