// Whether another paper run fits the memory the paper listing reports (paper/runs.py memory_state, admit).
import type { PaperMemory } from "../lib/paperApi";

const gib = (mib: number) => `${(mib / 1024).toFixed(1)} GiB`;

/** Why not even the smallest run fits, and what frees room, or null when one does: a start would be refused until
 *  then. As paper/runs.py admit() says it: stopping runs helps only if the smallest run fits with every run stopped;
 *  otherwise the budget or the host's memory must grow. The server decides each start by its own reservation. */
export function full(memory: PaperMemory | undefined): string | null {
  if (!memory || memory.free >= memory.smallest) return null;
  const why = memory.host_available !== null && memory.free < memory.budget - memory.reserved
    ? `The host has ${gib(memory.host_available)} available and keeps ${gib(memory.headroom)} free, too little for another paper run`
    : `Running paper runs reserve ${gib(memory.reserved)} of the ${gib(memory.budget)} paper memory, too little for another`;
  const room = memory.host_available === null ? Infinity : memory.host_available - memory.headroom + memory.reserved;  // with every run stopped
  if (memory.smallest <= Math.min(room, memory.budget)) return `${why}; stop one on the Runs page first`;
  return `${why}; stopping runs cannot free that much: ${memory.smallest <= room ? "raise the paper budget (TRADE_PAPER_MEMORY)" : "free memory on the host"}`;
}
