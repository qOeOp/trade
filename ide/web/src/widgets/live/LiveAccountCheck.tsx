import type { ReactNode } from "react";
import { dateTime, utcInstant } from "../../lib/time";
import { useTimeZone } from "../../state/timeZone";
import { Icon } from "../../icons/Icon";
import type { LiveAccountCheck as AccountCheck } from "../../model/liveTrading";
import { Spinner } from "../../ui/primitives";

const TITLE = { running: "Account check in progress", passed: "Last account check passed", failed: "Last account check failed",
  unknown: "Account check result unavailable" } satisfies Record<AccountCheck["state"], string>;

/** The result's mark before its line, so the outcome reads before the words: a green check, a red cross, a
 *  turning ring while it runs (a dashed one under reduced motion), a dashed ring while unknown. */
export const MARK: Record<AccountCheck["state"], ReactNode> = {
  passed: <Icon name="passed" size={16} tone="meets" />,
  failed: <Icon name="failed" size={16} tone="fail" />,
  running: <Spinner size={16} still="untested" className="text-icon" />,
  unknown: <Icon name="untested" size={16} className="text-fg-faint" />,
};

/** The canvas's line for a run's latest account check, its read time under it; Details has the whole check. */
export function LiveAccountCheck({ check }: { check: AccountCheck }) {
  const zone = useTimeZone();
  return <div className="space-y-1 text-small">
    <p className={`flex items-center gap-1.5 text-dense font-semibold ${check.state === "failed" ? "text-fail-fg" : "text-fg"}`}>
      <span aria-hidden="true" className="flex shrink-0">{MARK[check.state]}</span>{TITLE[check.state]}
    </p>
    <p className="text-fg-faint">{check.readAt ? <>Last read · <time dateTime={check.readAt}>{dateTime(utcInstant(check.readAt), zone)}</time></> : "Read time unknown"}</p>
  </div>;
}
