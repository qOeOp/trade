import { gateWords, type Gate, type Reading } from "../model/semantics";
import { pct } from "../lib/format";
import { Missing, Skeleton } from "../ui/Missing";

// A version's two readings as one badge: annual return and max drawdown, each with the same fixed
// padding to the badge's edges and to the divider (the second cell's left border), so the badge is as
// wide as its numbers; one face, size and weight. A version without readings shows its status in a
// badge with the same padding. The readings judge nothing: the border alone shows the development gate when it is
// read (`gate`), in the pass or the fail colour.
const ROOT = "box-border inline-flex h-[18px] shrink-0 items-center overflow-hidden rounded-badge border text-badge";
const CELL = "px-(--rb-pad)";

export function ReadingBadge({ reading, gate, status, hint, busy = false }: { reading: Reading | null; gate?: Gate; status?: string; hint?: string; busy?: boolean }) {
  if (!reading || reading.annual_return == null) {
    if (busy) return <span data-part="badge" className={`${ROOT} border-line bg-island`}><span className={CELL}><Skeleton className="w-7" /></span><span className={`${CELL} border-l border-line`}><Skeleton className="w-7" /></span></span>;
    return <span data-part="badge" className={`${ROOT} border-line text-fg-faint`}><span data-part="status" className={CELL} title={hint}>{status ?? <Missing />}</span></span>;
  }
  const edge = gate === true ? "border-meets" : gate === false ? "border-misses" : "border-line-strong";
  return (
    <span data-part="badge" data-gate={gate === undefined ? undefined : gate === true ? "pass" : gate === false ? "fail" : "undecided"} title={gateWords(gate) ?? undefined} className={`${ROOT} ${edge} bg-island`}>
      <span data-part="ret" className={`${CELL} text-fg`}>{pct(reading.annual_return)}</span>
      <span data-part="dd" className={`${CELL} self-stretch border-l border-line-strong leading-4 text-fg`}>
        {reading.max_drawdown == null ? <Missing /> : pct(reading.max_drawdown)}
      </span>
    </span>
  );
}
