import { useLayoutEffect, useRef } from "react";
import { Crashed } from "../ui/Crashed";
import { PanelHeader } from "../ui/PanelHeader";
import { atom, useAtom } from "../state/atom";
import type { Side } from "../state/shell";
import { Island } from "./Island";
import type { ToolWindow } from "./toolWindows";

type Shown = ToolWindow & { widget: { type: string } };
const STILL = atom<unknown>(null);

/** The island of one side, showing its open tool window under a header: its title, controls and
 *  actions. The stripe beside the island switches between the side's tool windows, as in IntelliJ. A window
 *  whose render throws says so in its own body (Crashed); the header and every other island keep working. */
export function ToolWindowIsland({ side, open }: { side: Side; open: Shown }) {
  const { Component } = open.renderer, Tools = open.tools;
  useAtom(open.watch ?? STILL);
  const own = useRef<HTMLDivElement>(null), shown = useRef(open.id);
  shown.current = open.id;
  useLayoutEffect(() => () => { const at = own.current; if (at) keepFocus(at, shown.current); }, []);
  return <div ref={own} className="contents"><Island id={side} header={<PanelHeader title={open.titled ? undefined : open.renderer.title} actions={open.actions()}>
    {Tools && <div className="flex min-w-0 flex-1 items-center gap-2"><Tools /></div>}
  </PanelHeader>}><Crashed name={open.renderer.title} reset={[open.id, open.widget]}><Component widget={open.widget as never} /></Crashed></Island></div>;
}

/** Hiding a tool window that holds keyboard focus (its header's Hide, ⇧Esc, its shortcut or the side's) removes
 *  the focused element with it, which leaves focus on <body>; it moves to the window's stripe button first. React
 *  runs this before it removes the island. */
function keepFocus(island: HTMLElement, id: string): void {
  if (island.contains(document.activeElement)) document.querySelector<HTMLElement>(`[data-tool-window="${CSS.escape(id)}"]`)?.focus();
}
