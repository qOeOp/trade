// Whether another paper run fits the memory the paper listing reports (paper/runs.py memory_state, admit).
import type { PaperMemory } from "../lib/paperApi";

const gib = (mib: number) => `${(mib / 1024).toFixed(1)} GiB`;

/** Why not even the smallest run fits, and what frees room, or null when one does: a start would be refused until
 *  then. Stopping a run frees room only while runs hold some of the paper memory. The server decides each start by its
 *  own reservation. */
export function full(memory: PaperMemory | undefined): string | null {
  if (!memory || memory.free >= memory.smallest) return null;
  const why = memory.host_available !== null && memory.free < memory.budget - memory.reserved
    ? `The host has ${gib(memory.host_available)} available and keeps ${gib(memory.headroom)} free, too little for another paper run`
    : `Running paper runs reserve ${gib(memory.reserved)} of the ${gib(memory.budget)} paper memory, too little for another`;
  return memory.reserved > 0 ? `${why}; stop one on the Runs page first` : `${why}; no paper run holds any of it, so it frees up only as other work on the host ends`;
}
