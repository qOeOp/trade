// Number and time formatting. A missing value is a plain hyphen; a negative number takes a true minus
// sign (U+2212), as wide as the plus and set tight against the figures.
import { dateTime, MISSING, utcInstant, type TimeZone } from "./time";
export { MISSING };
const minus = (s: string) => s.replace(/^-/, "\u2212");
// A value that rounds to zero prints as 0.00%, never −0.00%.
export const pct = (v?: number | null) => (v == null ? MISSING : minus(`${(+(v * 100).toFixed(2) || 0).toFixed(2)}%`));
/** A count with its noun, plural unless one: 1 version, 3 research runs. */
export const plural = (n: number, noun: string) => `${n} ${noun}${n === 1 ? "" : "s"}`;
/** Up to four names; of more, three and how many more. */
export const someOf = (names: readonly string[]) => names.length > 4 ? `${names.slice(0, 3).join(", ")} and ${names.length - 3} more` : names.join(", ");
/** A span of time, compact: 21d 4h, 3h 12m, 46m. */
export function duration(ms: number): string {
  const m = Math.max(0, Math.floor(ms / 60_000)), h = Math.floor(m / 60), d = Math.floor(h / 24);
  return d ? `${d}d ${h % 24}h` : h ? `${h}h ${m % 60}m` : `${m}m`;
}
/** How long ago, in the largest whole unit: 12 s, 4 min, 3 h, 2 d. */
export function ago(ms: number, now: number): string {
  const s = Math.max(0, Math.round((now - ms) / 1000));
  return s < 60 ? `${s} s` : s < 3600 ? `${Math.floor(s / 60)} min` : s < 86_400 ? `${Math.floor(s / 3600)} h` : `${Math.floor(s / 86_400)} d`;
}
/** A span of time without a zero part: 3h, 3h 12m, 2d, 46m. */
export const brief = (ms: number) => duration(ms).replace(/ 0[hm]$/, "");
/** The time between two moments (ms) as a clock to the minute shows them: 04:48:50 to 05:34:10 is 46m. */
export const clockSpan = (from: number, to: number) => Math.max(0, Math.floor(to / 60_000) - Math.floor(from / 60_000)) * 60_000;
export const ratio = (v?: number | null) => (v == null ? MISSING : v.toFixed(2));
export const when = (v?: string | null, zone: TimeZone = "UTC") => (v ? dateTime(utcInstant(v), zone, "minute") : "");
export const shortSha = (v?: string | null) => (v ? v.slice(0, 8) : MISSING);
/** A market day is the last day the market data includes, 2026-11-10; null for anything else. */
export const marketDay = (v?: string | null) => (v && /^\d{4}-\d\d-\d\d$/.test(v) ? v : null);
/** A market day in words: "through 2026-11-10", else the value as given. */
export const marketThrough = (v: string) => { const day = marketDay(v); return day ? `through ${day}` : v; };
/** Dollars, compact: $1.56T, $820M, $4.1K; `digits` after the point (two by default). */
export function usd(v?: number | null, digits = 2): string {
  if (v == null) return MISSING;
  const units = [[1e12, "T"], [1e9, "B"], [1e6, "M"], [1e3, "K"], [1, ""]] as const;
  const at = (d: number) => +(v / d).toFixed(digits);
  // Just under a unit, a value that rounds to 1000 of the smaller one reads in the larger: $1B, not $1000M.
  const i = units.findIndex(([d], k) => Math.abs(v) >= d || Math.abs(at(units[k + 1]?.[0] ?? 1)) >= 1000);
  const [d, unit] = units[i] ?? [1, ""];
  return minus(`$${at(d)}${unit}`);
}
/** A price to four significant figures, never in exponent form: 109,420, 3.412, 0.00001234. */
export const price = (v?: number | null) => (v == null ? MISSING
  : v >= 1000 ? Math.round(v).toLocaleString("en-US") : v.toLocaleString("en-US", { maximumSignificantDigits: 4 }));
/** A change already in percent, signed: +2.41%, −0.80%; zero unsigned. */
export const change = (v?: number | null, digits = 2) => {
  if (v == null) return MISSING;
  const s = (+v.toFixed(digits) || 0).toFixed(digits);
  return minus(`${+s > 0 ? "+" : ""}${s}%`);
};
/** A fraction as a signed percent: 0.0241 is +2.41%, −0.008 is −0.80%; zero unsigned. */
export const signedPct = (v?: number | null, digits = 2) => change(v == null ? null : v * 100, digits);
/** A funding rate (a fraction per period) in percent to four places: 0.0100%. */
export const funding = (v?: number | null) => (v == null ? MISSING : minus(`${(+(v * 100).toFixed(4) || 0).toFixed(4)}%`));
/** Whether a run of text without spaces is an identifier shown as a copyable chip: a path or URL, or a hash or
 *  ID (16 or more letters and digits with a digit among them). Code - a call, a list - stays text. */
export const isToken = (run: string) => !/[(),]/.test(run)
  && (/^(?:\/|~\/|\.{1,2}\/|[a-z][a-z0-9+.-]*:\/\/)/i.test(run) || /(?=[0-9a-z]*\d)[0-9a-z]{16,}/i.test(run));
/** A Nautilus money or quantity text ("99990.12 USDT", "0.010") as a number. */
export const amount = (value: unknown): number | null => {
  if (value == null) return null;
  const n = Number(String(value).split(" ")[0]);
  return Number.isFinite(n) ? n : null;
};

/** The decimals a journal number prints ("51200.3" → 1; -1 when it is not one): a quantity's is its contract's size precision. */
export const places = (v: unknown): number => {
  const m = /^-?\d+(?:\.(\d+))?$/.exec(String(v ?? "").split(" ")[0] ?? "");
  return m ? m[1]?.length ?? 0 : -1;
};
/** A float64 sum of quantities brought back to the `digits` decimals they print: 51200.3 − 30100.1 − 21100.2
 *  is 0, not 3.6e-12, so a closed position reads as flat. */
export const net = (sum: number, digits: number): number => Number(sum.toFixed(Math.max(digits, 0)));
/** A number with thousands separators and `digits` decimals (unknown: as few as it needs, up to 8). */
export const fixed = (value: unknown, digits = -1): string | null => {
  const n = amount(value);
  if (n == null) return null;
  let f = numbers.get(digits);
  if (!f) numbers.set(digits, (f = new Intl.NumberFormat("en-US", digits < 0 ? { maximumFractionDigits: 8 } : { minimumFractionDigits: digits, maximumFractionDigits: digits })));
  return f.format(n);
};
/** An amount with its sign, a true minus and none on what rounds to zero; a missing one as MISSING. */
export const signed = (n: number | null, digits = 2) => {
  if (n == null) return MISSING;
  const r = digits < 0 ? n : +n.toFixed(digits) || 0;
  return `${r > 0 ? "+" : r < 0 ? "−" : ""}${fixed(Math.abs(r), digits)}`;
};
const numbers = new Map<number, Intl.NumberFormat>();  // one formatter a number of decimals, kept
