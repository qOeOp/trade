// Everything the user can do by name: the palette lists these and the keyboard binds them.
import { cycleTheme, THEME_LABEL, type ThemeChoice } from "../state/theme";
import { requestFocus } from "../state/linking";
import { showLineage } from "../state/editors";
import { activeIsland, hideSide, paletteOpen, shell, showHistoryPage, showLivePage, showMarketPage, showRunsPage, toggleSide, toggleToolWindow, type Side } from "../state/shell";
import type { ToolPage } from "../model/toolScope";
import type { ToolWindow } from "./toolWindows";
import { executionPlane } from "../lib/plane";
import { openLiveCredentials, openLiveLaunch } from "../state/liveWorkspace";

export type Action = { id: string; label: string; keys?: string; binding?: string; whileTyping?: boolean; closes?: () => boolean; run: () => void };

/** `market`: the page's server has market data, so the Market page can open. `page`: the one shown. `theme`: the current
 *  choice, which the theme command names, so the caller rebuilds the list when it changes. */
export function commands(windows: readonly ToolWindow[], market: boolean, page: ToolPage, theme: ThemeChoice): Action[] {
  return [
    { id: "palette", label: "Go to a version or run a command", keys: "⌘K", binding: "$mod+KeyK", whileTyping: true, closes: () => paletteOpen.get(), run: () => paletteOpen.set(!paletteOpen.get()) },
    // From anywhere, without tabbing through every island first.
    { id: "toolbar", label: "Focus the main toolbar", keys: "⌥T", binding: "Alt+KeyT", whileTyping: true,
      run: () => document.querySelector<HTMLElement>("#main-toolbar button:not([disabled])")?.focus() },
    // Elsewhere Home is the browser's: it scrolls the page shown to its top.
    ...(page === "research" ? [{ id: "axis-start", label: "Back to the axis start", keys: "Home", binding: "Home", run: () => requestFocus("") }] : []),
    ...windows.map((w): Action => ({
      id: `tool:${w.id}`, label: `Toggle ${w.renderer.title}`, keys: w.shortcut?.keys, binding: w.shortcut?.binding,
      run: () => toggleToolWindow(w.id, w.side),
    })),
    ...(market ? [{ id: "market", label: "Toggle Market page",
      run: () => (shell.get().page === "market" ? showLineage() : showMarketPage()) }] : []),
    { id: "research", label: "Show the research page", keys: "⌥1", binding: "Alt+Digit1", run: showLineage },
    { id: "runs", label: "Toggle Runs page", keys: "⌥8", binding: "Alt+Digit8",
      run: () => (shell.get().page === "runs" ? showLineage() : showRunsPage()) },
    // An execution-plane Web refuses research history (lib/plane.ts).
    ...(executionPlane() ? [] : [{ id: "history", label: "Toggle Line-close history page",
      run: () => (shell.get().page === "history" ? showLineage() : showHistoryPage()) }]),
    { id: "live", label: "Open live runs", run: showLivePage },
    { id: "live:new", label: "New live run", run: openLiveLaunch },
    { id: "live:credentials", label: "Live settings…", run: openLiveCredentials },
    { id: "side:right", label: "Toggle right tool windows", keys: "⌘B", binding: "$mod+KeyB", run: () => toggleSide("right") },
    ...(!windows.some((w) => w.side === "bottom") ? [] : [{ id: "side:bottom", label: "Toggle bottom tool windows", keys: "⌘J", binding: "$mod+KeyJ", run: () => toggleSide("bottom") }]),
    { id: "hide-active", label: "Hide active tool window", keys: "⇧Esc", binding: "Shift+Escape", run: () => {
      const side = activeIsland.get() as Side;
      if (windows.some((w) => w.side === side && w.id === shell.get().open[side])) { hideSide(side); activeIsland.set("editor"); }
    } },
    { id: "theme", label: `Switch theme (now: ${THEME_LABEL[theme]})`, run: cycleTheme },
  ];
}
