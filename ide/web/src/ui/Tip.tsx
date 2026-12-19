import { cloneElement, type ReactElement, type ReactNode } from "react";
import { Tooltip } from "radix-ui";
import { TipArrow } from "../icons/marks";

/** Every tooltip's box, Radix's here and the charts' own (ChartTip in CandleChart.tsx): Element Plus's tooltip. */
export const TIP_BOX = "rounded-control border border-tooltip-border bg-tooltip px-3 py-1.5 text-dense leading-5 text-tooltip-fg drop-shadow-tooltip";

/** Elements a keyboard already reaches, and chart marks, which move with their chart's own keys. */
const REACHED = new Set(["a", "button", "input", "select", "textarea", "summary", "g", "rect", "circle", "path", "line", "text"]);

/** A tooltip on any element: 500ms before the first, instant for its neighbours (Provider in App). The box is
 *  positioned so the arrow sits on its padding edge, over its border. A plain element (a span, a label) takes focus,
 *  so the keyboard opens its tip as the pointer does. */
export function Tip({ content, children, side = "top" }: {
  content: ReactNode; children: ReactElement; side?: "top" | "bottom" | "left" | "right";
}) {
  if (content == null || content === "") return children;
  return (
    <Tooltip.Root>
      <Tooltip.Trigger asChild>{reachable(children) ? cloneElement(children as ReactElement<{ tabIndex?: number }>, { tabIndex: 0 }) : children}</Tooltip.Trigger>
      <Tooltip.Portal>
        <Tooltip.Content side={side} sideOffset={4} collisionPadding={8} arrowPadding={8}
                         className={`enter relative z-50 max-w-md ${TIP_BOX}`}>
          {content}
          <Tooltip.Arrow asChild><TipArrow /></Tooltip.Arrow>
        </Tooltip.Content>
      </Tooltip.Portal>
    </Tooltip.Root>
  );
}

const reachable = (child: ReactElement) => typeof child.type === "string" && !REACHED.has(child.type)
  && (child.props as { tabIndex?: number }).tabIndex === undefined;
