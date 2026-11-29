import { createPortal } from "react-dom";
import { useStore } from "@xyflow/react";
import type { FoldBar } from "../../model/lineageTree";
import type { LineageWidget } from "../../model/types";
import { v } from "../../theme/roles";
import { bounds, UNIT } from "./geometry";

/** Under the versions and edges (rows unstriped, so the background behind the data stays even; the
 *  crosshair marks the row under the pointer): the before-scope shading, and a rule down from each decision
 *  the ruler marks (dashed: a change of approach, solid: a line decision). The recommendation is not drawn
 *  here: a version's mark says it is recommended, and the toolbar's Recommended menu lists the versions it
 *  rested on in turn. Portalled into the viewport, not a node. */
export function Backdrop({ widget, folds, inset, head }: { widget: LineageWidget; folds: readonly FoldBar[]; inset: number; head: number }) {
  const viewport = useStore((s) => s.domNode?.querySelector(".react-flow__viewport") ?? null);
  const { left, top, right, bottom } = bounds(widget, folds, inset, head);
  const width = right - left, height = bottom - top;
  const X = (t: number) => t * UNIT - left;
  const scope = widget.axis.scope_start;
  if (!viewport) return null;
  return createPortal(
    <svg width={width} height={height} className="pointer-events-none absolute -z-10" style={{ left, top }}>
      {scope != null && <rect x={0} y={0} width={Math.max(0, Math.min(width, X(scope)))} height={height} fill={v("scope")} />}
      {[...new Map(widget.decisions.map((d) => [d.x, d.kind === "line_decision"])).entries()].map(([x, line]) => (
        <line key={x} x1={X(x) + 0.5} x2={X(x) + 0.5} y1={0} y2={height} stroke={v("line-strong")}
              strokeDasharray={line ? undefined : "4 3"} />
      ))}
    </svg>,
    viewport,
  );
}
