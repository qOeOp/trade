import { useEffect, useRef } from "react";
import { useReactFlow, useStoreApi, useViewport } from "@xyflow/react";
import type { FoldBar } from "../../model/lineageTree";
import type { LineageWidget } from "../../model/types";
import { axisView, useExpandedBranches, useFocusRequest, useLineageMode } from "../../state/linking";
import { selection } from "../../state/selection";
import { shell, showToolWindow } from "../../state/shell";
import { centredOn, home, panMs, rescaled, type Frame } from "./geometry";

/** The last focus request carried out and the last one answered with the version table: each once, so neither a new
 *  view nor a canvas started again does it a second time. */
export type Handled = { done: number | null; asked: number | null };

/** Publishes the canvas's pan for everything on the trial axis, opens it on the selected version, brings it back there
 *  when the fold changes, keeps what it shows when only the scale does, and carries out focus requests. */
export function AxisDriver({ widget, folds, positions, frame, handled }: { widget: LineageWidget; folds: readonly FoldBar[]; positions: ReadonlyMap<string, { x: number; y: number }>; frame: Frame; handled: Handled }) {
  const { x } = useViewport();
  const request = useFocusRequest();
  const mode = useLineageMode();
  const expanded = useExpandedBranches();
  const flow = useReactFlow();
  const store = useStoreApi();
  const folding = `${mode}:${[...expanded].join(",")}`, prev = useRef<{ folding: string; frame: Frame } | null>(null);
  /** How long a pan animates, from the pane's size on the page now: the store keeps its last visible size while the
   *  page is hidden, but the zoom transition reads the pane's, which is then 0 × 0. */
  const animate = (ms: number) => { const r = store.getState().domNode?.getBoundingClientRect(); return panMs(r?.width ?? 0, r?.height ?? 0, ms); };
  /** The pane's size on the page now, which the store may not have yet; the store's last visible one while it is hidden. */
  const pane = () => { const r = store.getState().domNode?.getBoundingClientRect(); return r?.width ? r : store.getState(); };
  useEffect(() => axisView.set({ x0: x, unit: frame.unit }), [x, frame.unit]);
  useEffect(() => {
    if (!flow.viewportInitialized) return;  // no pan is taken before
    const was = prev.current;
    prev.current = { folding, frame };
    if (was?.folding === folding) {
      if (was.frame.unit === frame.unit) return;
      const { width, height } = pane();
      void flow.setViewport({ ...rescaled(widget, folds, flow.getViewport(), was.frame, width, height, frame), zoom: 1 });
    } else {
      const id = selection.get() ?? widget.trail.at(-1)?.candidate ?? null;
      const at = id ? positions.get(id) : undefined;
      const { width, height } = pane();
      void flow.setViewport({ ...(at ? centredOn(widget, folds, at, width, height, frame) : home(widget, folds, frame)), zoom: 1 }, { duration: was ? animate(350) : 0 });
    }
  }, [folding, widget, folds, positions, flow, store, frame]);
  useEffect(() => {
    if (!flow.viewportInitialized || !request || request.n === handled.done) return;
    const at = positions.get(request.id);
    if (request.id && !at) {  // carried out once the canvas has it; the selected one, never folded, has no run yet and is in the version table
      if (handled.asked !== request.n && selection.get() === request.id && shell.get().page === "research") showToolWindow("table", "bottom");
      handled.asked = request.n;
      return;
    }
    handled.done = request.n;
    if (request.id === "") { void flow.setViewport({ x: home(widget, folds, frame).x, y: flow.getViewport().y, zoom: 1 }, { duration: animate(240) }); return; }
    const { width, height } = pane();
    if (at) void flow.setViewport({ ...centredOn(widget, folds, at, width, height, frame), zoom: 1 }, { duration: animate(240) });
  }, [request, widget, folds, positions, flow, store, frame, handled]);
  return null;
}
