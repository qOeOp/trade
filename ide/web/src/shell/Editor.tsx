import { runKey } from "../lib/paperApi";
import type { LineageWidget, SourcesWidget } from "../model/types";
import { useView, useWidget } from "../model/view";
import { useAtom } from "../state/atom";
import { viewStatus } from "../state/update";
import { useComparing } from "../state/editors";
import { useMarketView, useSnapshot } from "../state/market";
import { useSelection } from "../state/selection";
import { useShell } from "../state/shell";
import { useShown } from "../state/shown";
import { Crashed } from "../ui/Crashed";
import { Waiting } from "../ui/Waiting";
import { RENDERERS } from "../widgets/registry";
import { HistoryPage } from "../widgets/history/HistoryPage";
import { MarketPage } from "../widgets/market/MarketPage";
import { RunsPage } from "../widgets/paper/RunsPage";
import { SourceBar, SourceBody } from "../widgets/source/SourceView";
import { Island } from "./Island";

/** The editor island shows the shell's page: Market, Runs, History, or the research view, which follows
 *  the left tool window last chosen, as the views of one IDE window do: with Versions it shows the
 *  lineage, with Sources the open file (a version's source, or its change from its parent) under a
 *  header naming it. The lineage stays mounted while another view shows, so its view is kept. Before there is a view, Versions and
 *  Sources have nothing to show, so the editor says why. Each page draws inside its own Crashed, reset by
 *  what it shows, so a page whose render throws says so in place and the tool windows keep working. */
export function Editor() {
  const lineage = useWidget<LineageWidget>("lineage");
  const sources = useWidget<SourcesWidget>("sources");
  const id = useSelection(), diff = useComparing();
  const { page, last } = useShell();
  const files = page === "research" && last.left === "sources", runs = page === "runs", market = page === "market", history = page === "history";
  const Lineage = RENDERERS.lineage.Component;
  const code = files && id ? { id, diff, widget: sources } : null;
  const view = useView(), none = !view.line.name, status = useAtom(viewStatus);
  return (
    <Island id="editor" header={code && <SourceBar {...code} />}>
      {lineage && <div className={files || runs || market || history ? "hidden" : "h-full"}><Crashed name="Lineage" reset={lineage}><Lineage widget={lineage} /></Crashed></div>}
      {market && <MarketRegion />}
      {runs && <RunsRegion />}
      {history && <Crashed name="History" reset={view}><HistoryPage /></Crashed>}
      {code && <Crashed name="Source" reset={[id, diff, sources]}><SourceBody key={id} {...code} /></Crashed>}
      {none && !runs && !market && !history && <Waiting {...status} />}
      {!none && files && !code && <p className="grid h-full place-items-center text-dense text-fg-faint">Click a version to open its source</p>}
    </Island>
  );
}

// Each page's reset key is read here, beside its boundary, so what it subscribes to redraws that page alone.
function MarketRegion() {
  const snapshot = useSnapshot(), { path, coin } = useMarketView();
  return <Crashed name="Market" reset={[snapshot, path, coin]}><MarketPage /></Crashed>;
}

function RunsRegion() {
  const view = useView(), { version, stage, run, trial } = useShown();
  return <Crashed name="Runs" reset={[view, version, stage, run && runKey(run), trial?.trial_id]}><RunsPage /></Crashed>;
}
