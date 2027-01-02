// The launch page's plain words for why Live takes no run, or refused a step: what happened and who can change it,
// a refusal code only where nothing else is known.
import { REFUSAL_WORDS } from "../lib/liveRefusals";
import type { LaunchRow, LiveEnvironment, LiveTradingView } from "./liveTrading";

/** A fraction as the launch rows say it: one decimal of a percent. */
export const percent = (value: number) => `${(value * 100).toFixed(1)}%`;

/** How a remote machine's keys are saved, or the key `ref` removed: on the host itself, never here (deploy/remote/live-key). */
export const keyOnHost = (environment: LiveEnvironment, ref?: string) =>
  `The machine's API keys are ${ref ? "removed" : "saved"} on the machine itself: sudo /opt/trade-exec/live-key ${ref ? "remove" : "save"} --environment ${environment}${ref ? ` --ref ${ref}` : ""}`;

const REASONS: Record<string, string> = {
  LIVE_READING: "Reading Live.",
  LIVE_NOT_CONFIGURED: "This IDE has no Live: Live runs only from the release host's IDE. Open that IDE's Live page to start a run.",
  LIVE_UNAVAILABLE: "Live is not answering for this IDE. Refresh in a moment; if it stays away, check the Live service on the server.",
  AUTH_REQUIRED: "Your sign-in has expired. Sign in again; runs on the server continue.",
  LIVE_RELEASE_UNAVAILABLE: "Live is switching to a new release and takes no new runs for now. Wait, then refresh.",
  LIVE_RESPONSE_UNKNOWN: "Live did not answer clearly. Refresh in a moment.",
  EXEC_REMOTE_UNCONFIGURED: "A run on the real account needs a remote machine, and none is registered yet. Register one first.",
  EXEC_MACHINE_CHOICE: "Choose the machine this run trades on.",
  EXEC_PAGE_UNAVAILABLE: "This page's own server does not answer, so no machine can be read. Check that the IDE runs on this computer.",
  EXEC_MACHINE_READING: "This machine is being read again.",
  EXEC_LIVE_ABSENT: "This machine runs Paper only: it has no Live.",
  EXEC_RESPONSE_UNKNOWN: "This machine did not answer clearly. It is asked again in a moment.",
  EXEC_REMOTE_UNAVAILABLE: "This machine is not answering over SSH. Check that it is on, then refresh.",
  EXEC_REMOTE_HOST_KEY: "This machine's host key is not the one registered. Check the machine before you register it again.",
};

/** Why Live cannot take a run at all, said plainly with who can change it; null when it can. */
export function unavailableReason(view: LiveTradingView): string | null {
  const code = view.reason ?? (view.availability === "unavailable" ? "LIVE_UNAVAILABLE" : null);
  if (code === null) return null;
  return REASONS[code] ?? "Live takes no new runs right now. You can check its service on the server.";
}

/** Whether a machine's line of Run on says the whole of why it takes no run: it was not read, for a reason with words of its
 *  own. A machine that was read and is closed shows its state there, and the page says why. */
export const toldByLine = (view: LiveTradingView) => view.availability === "unavailable" && (view.reason ?? "LIVE_UNAVAILABLE") in REASONS;

// What `unavailableReason` says of Live being read, and of a service or machine that does not answer; the rest waits for someone.
const READ = new Set(["LIVE_READING", "EXEC_MACHINE_READING"]);
const SILENT = new Set(["LIVE_UNAVAILABLE", "LIVE_RESPONSE_UNKNOWN", "EXEC_PAGE_UNAVAILABLE", "EXEC_RESPONSE_UNKNOWN", "EXEC_REMOTE_UNAVAILABLE"]);
/** Whether what holds every row back is a read under way or no answer; neither when the user or the host must act. */
export const heldBy = (view: LiveTradingView): LaunchRow["asked"] => {
  const code = view.reason ?? (view.availability === "unavailable" ? "LIVE_UNAVAILABLE" : "");
  return READ.has(code) ? "reading" : SILENT.has(code) ? "silent" : undefined;
};

/** A refused launch step's code in plain words, with who can change it; `message`: what the server said with it. */
export function refusalText(code: string | undefined, message?: string): string {
  if (message && (code?.startsWith("EXEC_ACCOUNT_") || code === "LIVE_MEMORY")) return message;  // it names the machine and its run, or how much memory
  if (code && REFUSAL_WORDS[code]) return REFUSAL_WORDS[code];
  return code ? `${message || "Live refused this step."} (${code})` : "Live refused this step without a reason.";
}

/** A contract Paper and Live take, one quoted in USDT: letters and digits of any script, a non-ASCII coin included
 *  (market/sources.py SYMBOL). */
export const CONTRACT = /^[\p{L}\p{N}]+USDT$/u;

/** Contracts typed as words ("btcusdt, ETHUSDT"): distinct Binance USDT perpetuals in the order typed, upper-cased; null
 *  when the text names none, repeats one or names something else (live/configuration.py symbols). */
export function contractsOf(text: string | null): string[] | null {
  const symbols = (text ?? "").toUpperCase().split(/[\s,]+/).filter(Boolean);
  return symbols.length && new Set(symbols).size === symbols.length && symbols.every((symbol) => CONTRACT.test(symbol)) ? symbols : null;
}

/** The units a duration is typed in, largest first: a month is 30 days and a year 365; `max` is the largest the part
 *  holds before the next unit up takes it. */
export const SPAN_UNITS = [{ label: "y", name: "years", seconds: 31_536_000, max: 99 }, { label: "mo", name: "months", seconds: 2_592_000, max: 11 },
  { label: "d", name: "days", seconds: 86_400, max: 29 }, { label: "h", name: "hours", seconds: 3600, max: 23 }] as const;

/** Seconds below an hour, as minutes and seconds ("30 min", "15 min 5 s"); empty for none. */
export const restText = (seconds: number) => [Math.floor(seconds / 60) && `${Math.floor(seconds / 60)} min`, seconds % 60 && `${seconds % 60} s`].filter(Boolean).join(" ");

/** A whole, positive number of seconds in those units, largest first, then what is left below an hour ("1 mo 2 d",
 *  "2 h 15 min"): exactly the value sent. Null for anything else. */
export function spanText(seconds: string): string | null {
  if (!/^[1-9][0-9]*$/.test(seconds.trim())) return null;
  let rest = Number(seconds);
  const parts = SPAN_UNITS.map((unit) => { const n = Math.floor(rest / unit.seconds); rest -= n * unit.seconds; return n ? `${n} ${unit.label}` : ""; });
  return [...parts, restText(rest)].filter(Boolean).join(" ");
}
