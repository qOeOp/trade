import type { ReactNode } from "react";
import { Skeleton } from "../../ui/Missing";
import { BAND } from "./LinePanels";
import { BODY, CELL, COUNTS, ENDS, ROW, RULE } from "./LineRow";
import { SEGMENT_HEAD, TableFrame } from "./LineTable";
import { useNarrow } from "./narrow";
import { CLOSES, PIN, td } from "./RowCells";

/** The table before its line is read: the usual seven segments, twelve rows, names and notes of the usual length. */
const SEGMENTS = Array.from({ length: 7 }, (_, i) => i), ROWS = Array.from({ length: 12 }, (_, i) => i), TEXTS = { name: 11, note: 14 };

/** Two lines of a cell, one over the other, at the height the words take. */
const Two = ({ top, under }: { top: string; under: string }) =>
  <span className="flex flex-col gap-2"><Skeleton className={top} /><Skeleton className={under} /></span>;
/** A reading's key and value at its cell's two edges. */
const Pair = ({ k }: { k: string }) => <span className="flex items-center justify-between"><Skeleton className={k} /><Skeleton className="w-8" /></span>;
const Cell = ({ rule = false, end = false, children }: { rule?: boolean; end?: boolean; children: ReactNode }) =>
  <div className={`${CELL} ${rule ? RULE : end ? ENDS : ""}`}>{children}</div>;

/** The first line, open, while the history is read: its head row, its counts, its closing summary's band and its table,
 *  each in the place and size it takes once read, so nothing moves when it shows. */
export function LoadingLine() {
  const narrow = useNarrow();
  return (
    <div className={ROW}>
      <div className={`${ROW} h-11 bg-island-alt px-4`}>
        <Cell><Two top="w-56" under="w-12" /></Cell>
        <Cell><Two top="w-24" under="w-56" /></Cell>
        <Cell rule><Two top="w-20" under="w-12" /></Cell>
        <Cell rule><Two top="w-10" under="w-24" /></Cell><Cell end><Skeleton className="w-10" /></Cell>
        <Cell rule><Two top="w-10" under="w-16" /></Cell><Cell end><Skeleton className="w-10" /></Cell>
        {!narrow && <Cell rule><Skeleton className="w-64" /></Cell>}
        <Cell><Skeleton className="w-full" /></Cell>
      </div>
      <div className={BODY}>
        <div className={COUNTS}><span className="flex-1"><Skeleton className="w-80" /></span><Skeleton className="w-96" /></div>
        <div className={BAND}>{["w-full", "w-11/12", "w-3/4"].map((w) => <div key={w} className="flex h-4.5 items-center"><Skeleton className={w} /></div>)}</div>
        <TableFrame count={SEGMENTS.length} texts={TEXTS} segments={SEGMENTS.map((i) => <th key={i} className={SEGMENT_HEAD}><Skeleton className="w-12" /></th>)}>
          {ROWS.map((r) => (
            <tr key={r} className="h-11 *:border-b *:border-line">
              <td className={`${PIN[0]} px-2`}><Skeleton className="w-20" /></td>
              <td className={`${PIN[1]} px-2`}><Two top="w-10" under="w-14" /></td>
              <td className={td(2)}><Pair k="w-12" /></td><td className={td(3)}><Pair k="w-12" /></td><td className={td(4)}><Pair k="w-16" /></td>
              <td className={td(5)}><Pair k="w-5" /></td><td className={td(6)}><Pair k="w-10" /></td><td className={td(7, CLOSES)}><Pair k="w-4" /></td>
              {SEGMENTS.map((i) => <td key={i} className="p-0.5"><div className="skeleton h-10 rounded-xs" /></td>)}
            </tr>
          ))}
        </TableFrame>
      </div>
    </div>
  );
}
