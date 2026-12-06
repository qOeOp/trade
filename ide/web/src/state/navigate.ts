// Going from one page to another to show something: a version link (an Agent answer, the command palette)
// shows the version on the canvas, from any page; a replay picked in Details shows its backtest on the Runs page;
// a contract picked in the command palette shows its details on the Market page.
import { showLineage } from "./editors";
import { marketCoin } from "./market";
import { select } from "./selection";
import { shell, showMarketPage, showRunsPage, showToolWindow } from "./shell";
import { chooseTrial } from "./stage";

/** Selects `id` and brings it into view on the canvas, leaving the Market, Runs or History page for it. */
export function showVersion(id: string): void {
  select(id, { reveal: true });
  if (shell.get().page !== "research") showLineage();
}

/** Shows the backtest of replay `trial` of the selected version on the Runs page. */
export function showTrial(trial: number): void {
  chooseTrial(trial);
  showRunsPage();
}

/** Shows contract `symbol`'s details on the Market page, opening Details if the user had closed it. */
export function showCoin(symbol: string): void {
  marketCoin.set(symbol);
  showMarketPage();
  showToolWindow("inspector", "right");
}
