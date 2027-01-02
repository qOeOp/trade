// The shell's state: the page the editor shows (the research view, Market, Runs or History), which tool
// window is open in each slot (one per slot, as IntelliJ), the last one opened there, each slot's size in
// pixels, the island the user last worked in, and the command palette.
// The slots and sizes persist in browser storage when it is available. Right tools are shared; bottom tools follow the page, including
// when a saved layout or the side shortcut reopens them.
import { atom, persistedAtom, useAtom } from "./atom";
import { bottomToolOnPage, DEFAULT_BOTTOM, TOOL_PAGES, type ToolPage } from "../model/toolScope";
import { chooseStage } from "./stage";

export type Side = "right" | "bottom";
export const SIDES: readonly Side[] = ["right", "bottom"];
/** `source`: the research page shows the selected version's source in place of the lineage.
 *  `runsShown`, `marketShown`: that page has shown once, so it no longer opens its sides itself. */
type ShellState = {
  page: ToolPage; source: boolean;
  open: Record<Side, string | null>; last: Record<Side, string>; size: Record<Side, number>;
  runsShown?: boolean; marketShown?: boolean;
};

const DEFAULTS: ShellState = {
  page: "research", source: false,
  open: { right: "inspector", bottom: "progress" },
  last: { right: "inspector", bottom: "progress" },
  size: { right: 420, bottom: 260 },
};

const isState = (v: unknown): v is ShellState => {
  const s = v as ShellState | null;
  return !!s && TOOL_PAGES.includes(s.page) && typeof s.source === "boolean"
    && SIDES.every((side) => typeof s.size?.[side] === "number" && typeof s.last?.[side] === "string"
      && (s.open?.[side] === null || typeof s.open?.[side] === "string"));
};

export const shell = persistedAtom<ShellState>("rg-shell@7", DEFAULTS, isState);
export const useShell = () => useAtom(shell);
/** Whether the editor shows the Runs page. */
export const useOnRunsPage = () => useAtom(shell).page === "runs";
/** Whether the editor shows the Market page. */
export const useOnMarketPage = () => useAtom(shell).page === "market";

const update = (f: (s: ShellState) => ShellState) => {
  const s = f(shell.get()), fallback = DEFAULT_BOTTOM[s.page];
  shell.set({ ...s, source: s.source && s.page === "research",
    open: { ...s.open, bottom: s.open.bottom === null || bottomToolOnPage(s.open.bottom, s.page) ? s.open.bottom : fallback },
    last: { ...s.last, bottom: bottomToolOnPage(s.last.bottom, s.page) ? s.last.bottom : fallback ?? s.last.bottom },
  });
};

/** Whether this load followed a link from outside the IDE: not a reload, a step back or forward, or the IDE's own
 *  link (a line switch), each of which keeps the page the reader left. */
const arrived = () => {
  const entry = window.performance.getEntriesByType("navigation")[0] as PerformanceNavigationTiming | undefined;
  return entry?.type === "navigate" && !window.document.referrer.startsWith(`${window.location.origin}/`);
};
// A link naming a research line opens that line, or its refusal, not the page the reader last left (#4254).
if (shell.get().page !== "research" && new URLSearchParams(window.location.search).has("line") && arrived()) {
  update((s) => ({ ...s, page: "research" }));
}

/** The research page: the lineage, or with `source` the selected version's source. */
export const showResearchPage = (source: boolean) => update((s) => ({ ...s, page: "research", source }));

/** Opens `id` on `side`. */
export function showToolWindow(id: string, side: Side): void {
  update((s) => ({ ...s, open: { ...s.open, [side]: id }, last: { ...s.last, [side]: id } }));
}

/** Opens `id` on `side`, or hides the side when `id` is what it shows. */
export function toggleToolWindow(id: string, side: Side): void {
  if (shell.get().open[side] === id) hideSide(side); else showToolWindow(id, side);
}

/** Hides a side, or reopens the tool window last shown there. */
export function toggleSide(side: Side): void {
  update((s) => ({ ...s, open: { ...s.open, [side]: s.open[side] ? null : s.last[side] } }));
}

/** `page` in place of the editor. The first time it shows it opens Details at the right
 *  and `first` at the bottom; after that the sides stay as the user
 *  leaves them. */
const showPage = (page: "runs" | "market", flag: "runsShown" | "marketShown", first: string) => update((s) => {
  const shown = !!s[flag], right = shown ? s.open.right : "inspector";
  const bottom = shown ? s.open.bottom : first;
  return { ...s, page, [flag]: true, open: { ...s.open, right, bottom },
           last: { ...s.last, right: right ?? s.last.right, bottom: bottom ?? s.last.bottom } };
});

/** The Runs page, the first time with Trades at the bottom. */
export const showRunsPage = () => showPage("runs", "runsShown", "trades");
/** The Market page, the first time with Coins at the bottom. */
export const showMarketPage = () => showPage("market", "marketShown", "coins");

/** The History page (the line-close heatmap) in place of the editor, with no bottom tool window. */
export const showHistoryPage = () => update((s) => ({ ...s, page: "history", open: { ...s.open, bottom: null } }));

/** Live inside Runs. */
export const showLivePage = () => { chooseStage("live"); showRunsPage(); };

export const hideSide = (side: Side) => update((s) => ({ ...s, open: { ...s.open, [side]: null } }));

export function setSideSize(side: Side, px: number): void {
  const rounded = Math.round(px);
  if (shell.get().size[side] !== rounded) update((s) => ({ ...s, size: { ...s.size, [side]: rounded } }));
}

export const activeIsland = atom<string>("editor");
export const paletteOpen = atom<boolean>(false);

/** Back to the default page, sides and sizes. */
export const resetShell = () => shell.set(DEFAULTS);
