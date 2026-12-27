// The launch page's plain words for why Live takes no run, or refused a step: what happened and who can change it,
// never a refusal code.
import type { LiveTradingView } from "./liveTrading";

/** A fraction as the launch rows say it: one decimal of a percent. */
export const percent = (value: number) => `${(value * 100).toFixed(1)}%`;

/** How a remote machine's keys are saved: typed on the host itself, never here. */
export const KEYS_ON_HOST = "The machine's API keys are typed on the machine itself: sudo /opt/trade-exec/live-key save.";

/** Why Live cannot take a run at all, said plainly with who can change it; null when it can. */
export function unavailableReason(view: LiveTradingView): string | null {
  const code = view.reason ?? (view.availability === "unavailable" ? "LIVE_UNAVAILABLE" : null);
  if (code === null) return null;
  return {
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
  }[code] ?? "Live takes no new runs right now. You can check its service on the server.";
}

/** A refused launch step's code in plain words, with who can change it; `message`: what the server said with it. */
export function refusalText(code: string | undefined, message?: string): string {
  if (message && (code?.startsWith("EXEC_ACCOUNT_") || code === "LIVE_MEMORY")) return message;  // it names the machine and its run, or how much memory
  return (code && {
    LIVE_EVIDENCE_MISSING: "No replay backs this candidate yet. The Agent runs a replay of it at your wallet's balance on Live's contracts.",
    LIVE_EVIDENCE_BALANCE: "No replay started near your wallet's balance. The Agent replays the candidate at the wallet.",
    LIVE_CANDIDATE_FALSIFIED: "The line's closing history test found this candidate failing the closing rule. Select a candidate it passed.",
    LIVE_HISTORY_UNDECIDED: "The line's closing history test has not decided this candidate; Strategy says what it lacks. Select a candidate the test passed.",
    LIVE_PAPER_UNRECONCILED: "No sealed Paper run of this candidate on these contracts matches its replay yet. Run it in Paper, wait for the market to cover the run, then try again.",
    LIVE_CREDENTIAL_UNAVAILABLE: "The saved API key is no longer on the server. Save it again in Settings.",
    LIVE_CREDENTIAL_CHANGED: "The API key changed since the account was checked. Check the account again.",
    LIVE_CREDENTIAL_BUSY: "A Live run that has not ended still uses the saved API key. Stop or reconcile it first.",
    LIVE_MEMORY: "The machine has too little free memory for this run. Stop another run there, or give it more memory.",
    LIVE_ACCOUNT_OWNED: "Another Live run still holds the account. Stop or reconcile it first.",
    LIVE_ACCOUNT_NOT_FLAT: "The account holds positions or orders. Close them at Binance first.",
    LIVE_ACCOUNT_MODE: "The account's modes do not match what Live needs. Change them at Binance.",
    LIVE_MARGIN_MODE: "A contract is not on cross margin at this run's leverage with automatic margin addition off. Set it at Binance.",
    LIVE_CLOCK: "This server's clock is too far from Binance's. Sync the server's clock, then check again.",
    LIVE_MINIMUM_SIZE: "A contract's smallest order is more than 3 times the account's USDT equity. Add USDT, or choose other contracts.",
    LIVE_INSTRUMENT: "A contract is not an active USDT perpetual at Binance. Choose others.",
    TERMS_CHANGED: "A contract's terms at Binance differ from the market directory's when this run was prepared. Once the market has updated, change a setting or the contracts so the run is prepared again.",
    LIVE_INSTRUMENT_UNKNOWN: "Binance lists no such USDT perpetual here. Choose others.",
    LIVE_ACCOUNT_BINDING: "The saved API key no longer matches the one this run was prepared with. Check the account again.",
    LIVE_CREDENTIAL_FILE: "The saved API key could not be read on the server. Save it again in Settings.",
    LIVE_RUNTIME_VERSION: "This Live service's runtime is not the reviewed Nautilus version. Update Live on the server.",
    LIVE_ACCOUNT_UNAVAILABLE: "Binance did not answer the account read. Check again in a moment.",
    LIVE_ACCOUNT_RESPONSE: "Binance answered the account read incompletely. Check again in a moment.",
    LIVE_FUNDS: "The futures wallet does not cover the cash floor (85% of the wallet at the start). Add USDT at Binance.",
    LIVE_KEY_WITHDRAWAL: "This API key allows withdrawals. Turn that off at Binance, or save a key without it.",
    LIVE_KEY_UNVERIFIED: "Binance did not confirm the key's permissions. Try the account check again.",
    LIVE_KEY_IP_UNRESTRICTED: "A Live run needs an API key restricted to this server's IP. Set one at Binance.",
    LIVE_BUDGET: "The cash floor (85% of the futures wallet, to the cent) is not above 0. Add USDT at Binance.",
    LIVE_RELEASE_UNAVAILABLE: "Live is switching to a new release. Wait, then try again.",
    LIVE_CONFIG: "Live did not take these settings. The brake must be above 0 and at most 15 %; the duration whole seconds or empty; the leverage a whole number from 1 to 125.",
    LIVE_SOURCE_MISSING: "This version is no candidate Live can run: the research ledger does not hold it, or its source does not load. Select another version.",
    LIVE_SYMBOLS: "Live did not take these contracts. Name Binance USDT perpetuals such as BTCUSDT, each once.",
    LIVE_UNIVERSE: "The market directory gives these contracts no membership this month. Choose others, or wait for the market to update.",
    LIVE_IDENTITY_CHANGED: "The candidate, its runtime or the confirmation no longer matches what was prepared. Check the account again. For the remote host, this computer and the host must run the same version.",
    LIVE_PASSPHRASE_WRONG: "The passphrase is not the one set on the remote host. Start again and type it.",
    LIVE_PASSPHRASE_LOCKED: "Too many wrong passphrases: starts are paused for 15 minutes. Stop still works.",
    LIVE_PASSPHRASE_UNSET: "The remote host has no start passphrase yet. Its owner sets one there: sudo /opt/trade-exec/exec-passphrase.",
    LIVE_PASSPHRASE_UNAVAILABLE: "The remote host could not check the passphrase now. Try again; nothing was started.",
    LIVE_KEY_ON_HOST: KEYS_ON_HOST,
    EXEC_ADMISSION_UNAVAILABLE: "This computer's Live control, which reads the research checks for the remote host, is not answering. Nothing was sent to the host.",
    EXEC_REMOTE_UNAVAILABLE: "The machine is not answering over SSH, so nothing was started. Check that it is on, then try again.",
    EXEC_ACCOUNT_BUSY: "Another machine still holds the real account. Only one machine trades it at a time; nothing was started.",
    EXEC_ACCOUNT_UNREAD: "Another machine does not answer, so it cannot say whether it trades the real account. Check it, or confirm that it does not; nothing was started.",
    EXEC_BUSY: "The remote host is receiving other preparations. Send this one again in a moment.",
  }[code]) || "Live refused this step. Requests shows what it recorded.";
}

/** A contract as the market holds it, Paper and Live take it: letters and digits of any script, a non-ASCII coin
 *  included (market/sources.py SYMBOL). */
export const CONTRACT = /^[\p{L}\p{N}]+$/u;

/** Contracts typed as words ("btcusdt, ETHUSDT"): distinct Binance USDT perpetuals in the order typed, upper-cased; null
 *  when the text names none, repeats one or names something else (live/configuration.py symbols). */
export function contractsOf(text: string | null): string[] | null {
  const symbols = (text ?? "").toUpperCase().split(/[\s,]+/).filter(Boolean);
  return symbols.length && new Set(symbols).size === symbols.length && symbols.every((symbol) => CONTRACT.test(symbol) && symbol.endsWith("USDT") && symbol !== "USDT") ? symbols : null;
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
