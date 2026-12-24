import { Fragment, useLayoutEffect, useMemo, useState, type ReactNode } from "react";
import { inlines, markdownBlocks, type Block } from "../model/markdown";
import { useSize } from "./hooks/useSize";
import { withTokens, ZH } from "./Prose";
import { TextButton } from "./TextButton";

/** A line's bold, italic and code spans, drawn; with `chips`, hashes, IDs and paths in it as chips. */
const inline = (text: string, chips = true): ReactNode[] => {
  const words = (s: string) => chips ? withTokens(s) : s;
  return inlines(text).map((s, i) => s.kind === "bold" ? <strong key={i} className="font-semibold text-fg">{inline(s.text, chips)}</strong>
    : s.kind === "code" ? <code key={i} className="rounded-xs not-has-[button]:bg-fg/8 not-has-[button]:px-1">{words(s.text)}</code>
    : s.kind === "italic" ? <em key={i}>{s.text}</em> : <Fragment key={i}>{words(s.text)}</Fragment>);
};

/** A list item's mark and its text beside it, set in by its depth. */
const INDENT = ["", "pl-4", "pl-6"] as const;
function Drawn({ block }: { block: Block }) {
  if (block.kind === "heading") return <h4 className="pt-1 font-semibold text-fg">{inline(block.text)}</h4>;
  if (block.kind === "paragraph") return <p className="whitespace-pre-line">{inline(block.text)}</p>;
  return <div className={`flex gap-2 ${INDENT[Math.min(block.depth, 2)]}`}><span className="shrink-0 text-fg-faint">{block.mark}</span><span className="min-w-0">{inline(block.text)}</span></div>;
}

/** Markdown an Agent wrote. Taller than three lines, it folds to three, its text run together without the headings and
 *  the whole of it behind Show more at the third line's end (on the fill of the band it lies on, theme/base.css's
 *  --tint); else it is drawn whole. An unseen copy of the whole tells which, at every width. The folded text holds no
 *  chip: focusing one below the third line would scroll the fold. */
export function FoldedMarkdown({ text }: { text: string }) {
  const [open, setOpen] = useState(false), [tall, setTall] = useState(false), [ref, size] = useSize();
  const blocks = useMemo(() => markdownBlocks(text), [text]), whole = useMemo(() => blocks.map((b, i) => <Drawn key={i} block={b} />), [blocks]);
  const said = blocks.filter((b) => b.kind !== "heading");
  useLayoutEffect(() => { const el = ref.current; if (el) setTall(el.offsetHeight > 3 * parseFloat(getComputedStyle(el).lineHeight) + 1); }, [ref, size.width, size.height, whole]);
  const toggle = <TextButton aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "Show less" : "Show more"}</TextButton>;
  return (
    <div className={`relative ${ZH.test(text) ? "leading-zh" : "leading-normal"} wrap-anywhere`}>
      <div aria-hidden className="pointer-events-none invisible absolute inset-x-0 top-0 h-0 overflow-hidden"><div ref={ref} className="space-y-1.5">{whole}</div></div>
      {tall && !open ? <><p className="line-clamp-3">{(said.length ? said : blocks).map((b, i) => <Fragment key={i}>{inline(b.text, false)} </Fragment>)}</p>
        <span className="tinted absolute right-0 bottom-0 pl-2">{toggle}</span></>
        : <div className="space-y-1.5">{whole}{tall && <div className="-ml-1">{toggle}</div>}</div>}
    </div>
  );
}
