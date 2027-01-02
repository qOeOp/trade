import { useEffect, useMemo, type ReactNode } from "react";
import { Group, Panel, Separator, usePanelRef, type LayoutChangedMeta } from "react-resizable-panels";
import type { LineageWidget } from "../model/types";
import { useView, useWidget } from "../model/view";
import { bind } from "../lib/keys";
import { useOverviewService } from "../state/market";
import { usePaperPanel } from "../state/paper";
import { MachinesDialog } from "../widgets/machines/MachinesDialog";
import { PaperDialogs } from "../widgets/paper/PaperDialogs";
import { useLaunching } from "../state/liveRun";
import { useShown } from "../state/shown";
import { setSideSize, SIDES, useShell, type Side } from "../state/shell";
import { useTheme } from "../state/theme";
import { CommandPalette } from "./CommandPalette";
import { commands } from "./commands";
import { Dimming } from "./Dimming";
import { Editor } from "./Editor";
import { RunDriver } from "./RunDriver";
import { MainToolbar } from "./MainToolbar";
import { StatusBar } from "./StatusBar";
import { Stripe } from "./Stripe";
import { ToolWindowIsland } from "./ToolWindowIsland";
import { toolWindows } from "./toolWindows";

const MIN: Record<Side, number> = { left: 200, right: 260, bottom: 140 };
// The editor keeps at least this share of the width: a narrower window shrinks the sides first.
const EDITOR_MIN = "45%";

// The window as IntelliJ lays it out: toolbar and status bar on the frame; between them a stripe on
// each side and the islands: the open left tool window, the editor (the lineage canvas, a source or the
// Runs page) with the open bottom tool window under it, and the open right tool window. The run the Runs
// page shows is worked out once (RunDriver), as Details, the Trades window and the toolbar read it on
// either page. A hidden side takes no space; sizes are
// pixels and come back when a side reopens. The window's width bounds every row, so a long name or
// a wide table scrolls or truncates inside its island instead of pushing the sides off screen.
export function Shell({ notices }: { notices: ReactNode }) {
  const view = useView();
  const lineage = useWidget<LineageWidget>("lineage");
  const paper = usePaperPanel();
  const overview = useOverviewService(), market = overview === "present" || overview === "offline";
  const { open, size, page } = useShell();
  // Live's launch page has the whole height: it shows no run whose trades Trades could list, and Trades returns with one.
  const { stage } = useShown(), launching = useLaunching() && page === "runs" && stage === "live";
  const windows = useMemo(() => toolWindows(view.widgets, market, page).filter((w) => !launching || w.side !== "bottom"), [view.widgets, market, page, launching]);
  const theme = useTheme();
  const actions = useMemo(() => commands(windows, market, page, theme), [windows, market, page, theme]);
  useEffect(() => bind(actions.flatMap((a) => (a.binding ? [{ keys: a.binding, run: a.run, whileTyping: a.whileTyping, closes: a.closes }] : []))), [actions]);
  const shown = (side: Side) => windows.find((w) => w.side === side && w.id === open[side]);
  const left = shown("left"), right = shown("right"), bottom = shown("bottom");
  const refs = { left: usePanelRef(), right: usePanelRef(), bottom: usePanelRef() };
  // Sizes are kept only when the user drags a boundary; re-layouts from opening or closing a side are not.
  const keep = (_: unknown, meta: LayoutChangedMeta) => {
    if (!meta.isUserInteraction) return;
    for (const s of SIDES) { const px = refs[s].current?.getSize().inPixels; if (px) setSideSize(s, px); }
  };
  const side = (s: Side, w: NonNullable<typeof left>) => (
    <Panel id={s} panelRef={refs[s]} defaultSize={size[s]} minSize={MIN[s]}>
      <ToolWindowIsland side={s} open={w} />
    </Panel>
  );
  return (
    <div className="grid h-full grid-cols-[minmax(0,1fr)] grid-rows-[auto_minmax(0,1fr)_auto] overflow-hidden bg-frame">
      <Dimming />
      <RunDriver />
      <div className="min-w-0">
        <MainToolbar />
        {/* In the layout, not over it: a notice stays until it is closed and may cover no control, a run's Stop above all. */}
        <div className="grid gap-2 px-(--stripe-w) pb-2 empty:hidden">{notices}</div>
      </div>
      <div className="flex min-h-0 min-w-0">
        <Stripe side="left" windows={windows} actions={actions} />
        <Group orientation="horizontal" className="min-w-0 flex-1" onLayoutChanged={keep}>
          {left && <>{side("left", left)}<Separator aria-label="Resize left tool window" /></>}
          <Panel id="centre" minSize={EDITOR_MIN}>
            <Group orientation="vertical" onLayoutChanged={keep}>
              <Panel id="editor" minSize="25%">
                <Editor />
              </Panel>
              {bottom && <><Separator aria-label="Resize bottom tool window" />{side("bottom", bottom)}</>}
            </Group>
          </Panel>
          {right && <><Separator aria-label="Resize right tool window" />{side("right", right)}</>}
        </Group>
        <Stripe side="right" windows={windows} actions={actions} />
      </div>
      <StatusBar />
      <CommandPalette lineage={lineage} actions={actions} />
      {paper && <PaperDialogs />}
      {paper && <MachinesDialog />}
    </div>
  );
}
