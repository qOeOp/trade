// The versions the lineage's fold hides now (model/lineageTree.ts compactLineage, as the canvas and the version tree
// draw it), so the charts under it can follow the fold. Charts leave these versions' runs out of what they draw but
// count them and keep them in what they compute, so the fold never hides how many runs the line has tried. A failed
// attempt a later revision retires takes no lineage row but is not folded: the version table keeps it.
import { useMemo } from "react";
import { compactLineage } from "../model/lineageTree";
import type { LineageWidget } from "../model/types";
import { useWidget } from "../model/view";
import { expandedBranches, lineageMode, useExpandedBranches, useLineageMode } from "../state/linking";
import { useSelection } from "../state/selection";

const NONE: ReadonlySet<string> = new Set();

export function useFolded(): ReadonlySet<string> {
  const lineage = useWidget<LineageWidget>("lineage"), mode = useLineageMode(), expanded = useExpandedBranches(), selected = useSelection();
  return useMemo(() => {
    if (!lineage) return NONE;
    const { widget, hiddenCount, retired } = compactLineage(lineage, mode, selected, expanded);
    if (!hiddenCount) return NONE;
    const kept = new Set([...widget.nodes.map((n) => n.id), ...retired.map((r) => r.id)]);
    return new Set(lineage.nodes.flatMap((n) => (kept.has(n.id) ? [] : [n.id])));
  }, [lineage, mode, selected, expanded]);
}

/** Whether the lineage has versions its fold would hide, so "Fold unrecommended" has something to fold. */
export function useFoldable(): boolean {
  const lineage = useWidget<LineageWidget>("lineage"), mode = useLineageMode(), expanded = useExpandedBranches(), selected = useSelection();
  return useMemo(() => {
    if (!lineage) return false;
    const { counts } = compactLineage(lineage, mode, selected, expanded);
    return counts.all > counts.core;
  }, [lineage, mode, selected, expanded]);
}

/** Every version shown again, as the lineage's "Expand all". */
export const unfold = () => { lineageMode.set("all"); expandedBranches.set(new Set()); };

/** Unrecommended versions folded again, as the lineage's "Fold unrecommended". */
export const fold = () => { lineageMode.set("core"); expandedBranches.set(new Set()); };
