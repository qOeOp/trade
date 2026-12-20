import { useMemo } from "react";
import type { LineageWidget, SummaryWidget } from "../model/types";
import { ACTIVE } from "../model/chain";
import { ancestors, lineageTree } from "../model/lineageTree";
import { useView, useWidget } from "../model/view";
import { marketThrough, plural } from "../lib/format";
import { useAtom } from "../state/atom";
import { useBacktest, type Loaded } from "../state/backtest";
import { requestFocus, useHovered } from "../state/linking";
import { notice, usePaperRuns } from "../state/paper";
import { select, useSelection } from "../state/selection";
import { useRunData } from "../state/runData";
import { viewStatus } from "../state/update";
import { useOnMarketPage, useOnRunsPage } from "../state/shell";
import { paperTab } from "../state/stage";
import { useShown } from "../state/shown";
import { Breadcrumbs } from "../ui/Breadcrumbs";
import { MarketImportStatus } from "../widgets/market/MarketImportStatus";
import { PaperStartStatus } from "../widgets/paper/PaperStartStatus";
import { Tip } from "../ui/Tip";
import { UpdateStatus } from "../widgets/UpdateStatus";
import { PublicCopyStatus, ReleaseStatus } from "../widgets/About";
import { VersionLine } from "../widgets/VersionLine";
import { BackupStatus } from "../widgets/ledger/BackupStatus";

/** Where the stage the Runs page shows comes from. */
const SOURCE = { backtest: "", paper: " · 1m bars · Binance public data · Sandbox fills", live: " · native execution observations" } as const;
const EXECUTION: Record<string, string> = { bars: "1m bars", quotes: "aggTrades quotes" };
/** The backtest's: its daily series (a contract's daily bars on a contract's chart), the runtime image (by
 *  its end) and the last day of the market data it read, how it filled; or, in the failure colour, why its report is
 *  not to be had. */
function backtestSource(l: Loaded | null, contract: boolean): { text: string; failed: boolean } {
  if (l?.kind === "absent") return { text: ` · ${l.message}`, failed: true };
  if (l?.kind !== "ready") return { text: "", failed: false };
  const { image, execution, market } = l.b, digest = image?.replace(/^sha256:/, "");
  return { text: [contract ? " · 1d bars" : " · 1d series", digest && `image …${digest.slice(-6)}`, market && `market ${marketThrough(market)}`, execution && (EXECUTION[execution] ?? execution)]
    .filter(Boolean).join(" · "), failed: false };
}

/** Where the stage the Runs page shows comes from, after its name. */
function StageSource({ className }: { className: string }) {
  const { stage, name } = useShown(), backtest = useBacktest();
  // The chart's view: the run's, else (a version with no paper run) a contract only while its backtest traded it.
  const tab = useAtom(paperTab), chart = useRunData()?.view ?? (backtest?.kind === "ready" && backtest.b.cycles.some((c) => c.symbol === tab) ? tab : null);
  const tested = backtestSource(stage === "backtest" ? backtest : null, !!chart && chart !== "equity");
  return stage && <span className={className}>{name}{SOURCE[stage]}<span className={tested.failed ? "text-fail-fg" : ""}>{tested.text}</span></span>;
}

const lineCounts = (s: SummaryWidget) => `${plural(s.candidates, "version")} · ${plural(s.research_runs, "research run")} · ${s.masked_runs} ineligible`;

/** The window's bottom row, on the frame, as IntelliJ's: the path to the selected version (line ›
 *  ancestors › version, each step clickable) at the left, then on the Runs page where the stage it shows
 *  comes from, and the last notice; the version under the pointer, else the selected one, as its
 *  VersionLine and the line's counts at the right, after the public copy's fault (when it has one), a ledger kept
 *  here only (or its second backup out of reach), the market
 *  import's state (when the server has its status) and the graph's update, and on the Runs page after the count of running paper runs
 *  missing data or protection. Before there is a view, why there is none takes the path's place on the Runs and
 *  Market pages (the editor says it otherwise). */
export function StatusBar() {
  const { line } = useView();
  const lineage = useWidget<LineageWidget>("lineage");
  const summary = useWidget<SummaryWidget>("summary");
  const tree = useMemo(() => (lineage ? lineageTree(lineage) : null), [lineage]);
  const hovered = useHovered();
  const selected = useSelection();
  const id = hovered && hovered.length === 1 ? hovered[0] : null;
  const focus = id && id !== selected ? lineage?.nodes.find((n) => n.id === id) : undefined;
  const path = selected && tree ? [...ancestors(tree, selected), selected] : [];
  const said = useAtom(notice), status = useAtom(viewStatus);
  const runs = useOnRunsPage(), market = useOnMarketPage(), live = useShown().stage === "live" && runs;
  const gapped = (usePaperRuns()?.runs ?? []).filter((r) => ACTIVE.has(r.state) && (r.readings?.missing_bars ?? 0) + (r.readings?.protection_gaps ?? 0) > 0).length;
  return (
    <footer className="flex h-(--status-h) shrink-0 items-center gap-4 px-(--frame-inset) text-small text-fg-faint">
      {!live && !line.name && !status.busy && (runs || market) && <span role="status" className="min-w-0 truncate text-fg-muted">{status.text}</span>}
      {live && <span className="min-w-0 truncate">Execution runs independently of this page</span>}
      {!live && !market && line.name && <Breadcrumbs items={[
        { id: "line", label: line.name, onSelect: () => requestFocus("") },
        ...path.map((v) => ({ id: v, label: v, onSelect: () => select(v, { reveal: true }) })),
      ]} />}
      {runs && <StageSource className="min-w-0 truncate text-fg-muted" />}
      {!live && <PaperStartStatus />}
      {!live && said && <Tip content={said.text} side="top"><span role="status" className={`min-w-0 truncate ${said.failed ? "text-fail-fg" : "text-fg-muted"}`}>{said.text}</span></Tip>}
      <span className="ml-auto flex shrink-0 items-center gap-4 pr-2">
        {runs && !live && gapped > 0 && <span className="text-misses-fg">{plural(gapped, "running paper run")} with missing bars or protection gaps</span>}
        <PublicCopyStatus />
        <BackupStatus />
        <ReleaseStatus />
        <MarketImportStatus />
        <UpdateStatus />
        {!live && !market && (hovered && hovered.length > 1 ? <span className="text-fg-muted">{plural(hovered.length, "version")}</span>
          : focus && <VersionLine node={focus} targets={lineage?.targets ?? null} />)}
        {!market && summary && <span>{lineCounts(summary)}</span>}
      </span>
    </footer>
  );
}
