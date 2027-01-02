// The Live launch page's Contracts row (model/liveLaunch.ts): the list it offers, where that comes from and what it
// leaves out.
import { someOf } from "../lib/format";
import { contractsOf } from "./liveLaunchText";
import type { LaunchRow, LiveSource } from "./liveTrading";

type Edits = Readonly<Record<string, string>>;
/** The contracts as chosen here, else those of the candidate's last research replay the current month's universe holds
 *  and Binance trades (as Paper offers them); null while there are none. */
const contractsText = (source: LiveSource | null, edits: Edits) =>
  edits.contracts ?? (source?.lastSymbols?.length ? source.lastSymbols.join(", ") : null);
/** Whether the offered contracts are this month's pool; without the month's universe (`outside` null) they are the replay's own. */
const offersPool = (found: LiveSource | null) => !!found?.pool && found.outside !== null;
/** What the offered contracts are when the last research replay ran on the pool, then the contracts this page does not
 *  offer, and why; "" without either. */
const leftOutText = (found: LiveSource | null) => !found ? "" : [found.pool ? offersPool(found) ? "Its last research replay ran on the pool: this is the pool of this month."
  : "Its last research replay ran on the pool, but the market directory does not hold this month's yet: these are that replay's own contracts." : "", ...[
  [found.outside, "not in the current month's universe"] as const, [found.stopped, "not trading on Binance now"] as const,
].flatMap(([symbols, why]) => symbols?.length ? [`${symbols.length} of ${offersPool(found) ? "the pool's" : "its last research replay's"} contracts are ${why}: ${someOf(symbols)}.`] : [])].filter(Boolean).join(" ");
/** The contracts this page would prepare: distinct USDT perpetuals, or null when the text names none or a malformed one. */
export const launchSymbols = (source: LiveSource | null, edits: Edits) => contractsOf(contractsText(source, edits));

/** `asked`: the candidate, whose last replay names them, is being read or not answered for.
 *  `closed`, `missing`: why Live, or the version's candidate, is not there to take them from. */
export function contractsRow(source: LiveSource | null, edits: Edits, closed: string | null, missing: string, asked?: LaunchRow["asked"]): LaunchRow {
  const found = source?.read === "found" ? source : null, symbols = launchSymbols(source, edits), contracts = contractsText(source, edits);
  return { id: "contracts", label: "Contracts", value: contracts, source: edits.contracts === undefined && contracts !== null ? offersPool(found) ? "The pool of this month" : "Last research replay of this candidate" : "",
    contracts: { from: edits.contracts !== undefined ? "changed here" : offersPool(found) ? "this month's pool" : "last research replay", offered: source?.lastSymbols ?? [], list: offersPool(found) ? "This month's pool" : "Last replay's" },
    editable: true, required: true, asked: contracts === null ? asked : undefined, mark: symbols ? "pass" : contracts === null && asked ? "wait" : "fail",
    reason: contracts !== null && !symbols ? contracts ? "Binance USDT perpetuals such as BTCUSDT, each once." : "Choose at least one contract."
      : closed ?? (!symbols ? found ? leftOutText(found) ? `${leftOutText(found)} Choose others, such as BTCUSDT.`
        : "No research replay of this candidate to take them from. Choose them, such as BTCUSDT." : missing
      : [symbols.length > 1 ? "One strategy instance on each contract." : "", edits.contracts === undefined ? leftOutText(found) : ""].filter(Boolean).join(" ") || null) };
}
