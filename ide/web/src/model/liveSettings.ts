// A Live run's settings as the page sends them to Live (state/liveTrading.ts prepare), which the launch page checks.

/** The drawdown brake as Live is sent it: a fraction of the percentage typed, to a hundredth of a basis point (NaN
 *  for text that is no number). */
export const brakeFraction = (percentage: string) => Math.round(Number(percentage) * 1e4) / 1e6;
/** The run's duration as Live is sent it: null (until stopped) for nothing typed or 0 (the duration field's empty
 *  value), whole seconds of 1 or more, or undefined for anything else, which Live refuses (live/configuration.py
 *  run_config). */
export function durationSeconds(text: string | null): number | null | undefined {
  if (!text || Number(text) === 0) return null;
  const seconds = Number(text);
  return Number.isInteger(seconds) && seconds >= 1 ? seconds : undefined;
}
