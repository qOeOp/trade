import type { ReactNode } from "react";
import { useSize } from "./hooks/useSize";

/** Its children in a box that eases to their new height instead of jumping, so what stands below slides. */
export function Eased({ children }: { children: ReactNode }) {
  const [ref, { width, height }] = useSize();
  return <div className="glide overflow-hidden" style={{ height: width ? height : undefined }}><div ref={ref}>{children}</div></div>;
}
