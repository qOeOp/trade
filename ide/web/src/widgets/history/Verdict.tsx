import type { ReactNode } from "react";
import { MISSING } from "../../lib/format";
import { Tip } from "../../ui/Tip";

/** A verdict on one line, left-aligned: the word, then for a part two fixed slots naming the target it falls short of
 *  (return, DD), each blank when it holds, so rows read down as columns; the numbers are in the tip. */
export const Verdict = ({ ok, tip: why, short }: { ok: boolean | null | undefined; tip?: ReactNode; short?: { ret: boolean; dd: boolean } }) => {
  const body = <span className="inline-flex items-baseline gap-2 whitespace-nowrap">
    <span className={`w-14 ${ok === true ? "text-meets-fg" : ok === false ? "text-misses-fg" : "text-fg-faint"}`}>{ok === true ? "Meets" : ok === false ? "Misses" : MISSING}</span>
    {short && <><span className="w-12 font-normal text-misses-fg">{short.ret ? "return" : ""}</span>
      <span className="w-6 font-normal text-misses-fg">{short.dd ? "DD" : ""}</span></>}</span>;
  return why ? <Tip content={why}>{body}</Tip> : body;
};
