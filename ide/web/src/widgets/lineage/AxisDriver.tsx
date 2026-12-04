import { useEffect, useRef } from "react";
import { useReactFlow, useStoreApi, useViewport } from "@xyflow/react";
import type { FoldBar } from "../../model/lineageTree";
import type { LineageWidget } from "../../model/types";
import { axisView, useExpandedBranches, useFocusRequest, useLineageMode } from "../../state/linking";
import { selection } from "../../state/selection";
import { centredOn, home, panMs, UNIT } from "./geometry";

/** Publishes the canvas's pan for everything on the trial axis, and carries out focus requests. */
export function AxisDriver({ widget, folds, positions, inset, head }: { widget: LineageWidget; folds: readonly FoldBar[]; positions: ReadonlyMap<string, { x: number; y: number }>; inset: number; head: number }) {
  const { x } = useViewport();
  const request = useFocusRequest();
  const mode = useLineageMode();
  const expanded = useExpandedBranches();
  const flow = useReactFlow();
  const store = useStoreApi();
  const done = useRef<number | null>(null);  // each request once: a new view does not bring the canvas back to it
  const prevKey = useRef(`${mode}:${expanded.size}`);
  useEffect(() => axisView.set({ x0: x, unit: UNIT }), [x]);
  useEffect(() => {
    const key = `${mode}:${[...expanded].join(",")}`;
    if (prevKey.current !== key) {
      prevKey.current = key;
      const id = selection.get() ?? widget.trail.at(-1)?.candidate ?? null;
      const at = id ? positions.get(id) : undefined;
      const { width, height } = store.getState();
      void flow.setViewport({ ...(at && width > 0 ? centredOn(widget, folds, at, width, height, inset, head) : home(widget, folds, inset, head)), zoom: 1 }, { duration: panMs(width, height, 350) });
    }
  }, [mode, expanded, widget, folds, positions, flow, store, inset, head]);
  useEffect(() => {
    if (!request || request.n === done.current) return;
    const at = positions.get(request.id);
    if (request.id && !at) return;  // a version still to come: carried out once a view has it
    done.current = request.n;
    const { width, height } = store.getState();
    if (request.id === "") { void flow.setViewport({ x: home(widget, folds, inset, head).x, y: flow.getViewport().y, zoom: 1 }, { duration: panMs(width, height, 240) }); return; }
    if (at) void flow.setViewport({ ...centredOn(widget, folds, at, width, height, inset, head), zoom: 1 }, { duration: panMs(width, height, 240) });
  }, [request, widget, folds, positions, flow, store, inset, head]);
  return null;
}
