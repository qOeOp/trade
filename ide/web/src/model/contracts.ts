// A list of contracts as the page shows and changes it (ui/Contracts.tsx): the line that names it, and what ticking,
// typing and clearing make of it. What is sent is the list itself, in the order it was offered, then as added.
import { CONTRACT } from "./liveLaunchText";

const FEW = 3;
/** A run's contracts as the page names them: up to three by name, more as "12 contracts". */
export const contracts = (symbols: readonly string[]) => (symbols.length > FEW ? `${symbols.length} contracts` : symbols.join(", "));
/** Whether the line says it all, so there is no panel to open. */
export const named = (symbols: readonly string[]) => symbols.length <= FEW;

/** How a list names each of its contracts: without USDT where all are quoted in it. */
export const shortName = (symbols: readonly string[]) => symbols.every((s) => s.endsWith("USDT"))
  ? (symbol: string) => symbol.slice(0, -4) : (symbol: string) => symbol;

/** The contracts typed or pasted, a bare coin taken as its USDT contract. */
const typed = (query: string) => [...new Set(query.toUpperCase().split(/[\s,]+/).filter(Boolean))].map((s) => (/.USD[TC]$/.test(s) ? s : `${s}USDT`));

/** The panel's list: what was offered, then what was added to it. */
export const members = (offered: readonly string[], chosen: readonly string[]) => [...new Set([...offered, ...chosen])];

/** What the search box does to `all`: the contracts it finds, and those it can choose: what it names whole, or several, or
 *  what no contract holds. Part of a name only finds: "sol" is not SOLVUSDT. */
export function searched(query: string, all: readonly string[], chosen: readonly string[]): { shown: readonly string[]; add: readonly string[]; bad: readonly string[] } {
  const words = query.toUpperCase().split(/[\s,]+/).filter(Boolean);
  if (!words.length) return { shown: all, add: [], bad: [] };
  const shown = all.filter((s) => words.some((w) => s.includes(w))), missing = typed(query).filter((s) => !chosen.includes(s));
  const open = words.length > 1 || !shown.length ? missing : missing.filter((s) => s === words[0] || all.includes(s));
  return { shown, add: open.filter((s) => CONTRACT.test(s)), bad: open.filter((s) => !CONTRACT.test(s)) };
}

/** `chosen` with `symbols` in or out, in the order of `offered`, then as added. */
export function changed(offered: readonly string[], chosen: readonly string[], symbols: readonly string[], on: boolean): string[] {
  const next = new Set(on ? [...chosen, ...symbols] : chosen.filter((s) => !symbols.includes(s)));
  return [...offered.filter((s) => next.has(s)), ...[...next].filter((s) => !offered.includes(s))];
}
