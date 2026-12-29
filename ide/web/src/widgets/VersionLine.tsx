import type { LineageNode } from "../model/types";
import { ROLE } from "../model/semantics";
import { useGates } from "../state/testing";
import { RoleMark } from "../icons/marks";
import { PredictionMark } from "./PredictionMark";
import { ReadingBadge } from "./ReadingBadge";

/** A version's name alone, where the page has no reading of it (the release host). */
export const VersionName = ({ version }: { version: string }) => {
  const [name, revision] = version.split("@");
  return <span className="flex min-w-0 font-mono"><span className="truncate font-semibold">{name}</span>{revision && <span className="shrink-0 text-fg-faint">@{revision}</span>}</span>;
};

// One version on one line, the same wherever it appears (canvas, tree, palette, status bar): role
// mark, reading badge, a fixed slot for the prediction mark, then the name, at fixed gaps. A version that
// lost eligibility has no badge, and `dim` fades all but its mark (the only red on it) to 40%. The badge's edge shows
// the development gate of its research runs once the line's testing reading is read.
export function VersionLine({ node, dim = false }: {
  node: Pick<LineageNode, "id" | "role" | "prediction" | "failed_predictions" | "reading" | "trials">; dim?: boolean;
}) {
  const gate = useGates()(node.trials);
  const [name, revision] = node.id.split("@");
  const fade = dim ? "opacity-40" : "";
  return (
    <span className="inline-flex items-center gap-(--vl-gap) whitespace-nowrap">
      <span data-part="mark" className="grid"><RoleMark role={node.role} /></span>
      {node.role !== "masked" && <ReadingBadge reading={node.reading} gate={gate} status={ROLE[node.role]?.short} hint={ROLE[node.role]?.label} />}
      <span data-part="pred" className={`grid w-(--pred-slot) shrink-0 place-items-center ${fade}`}><PredictionMark prediction={node.prediction} failed={node.failed_predictions} /></span>
      <span data-part="name" className={`font-mono text-small ${fade} ${node.role === "superseded" ? "text-fg-muted" : "text-fg"}`}>
        {name}<span className="text-fg-faint">@{revision}</span>
      </span>
    </span>
  );
}
