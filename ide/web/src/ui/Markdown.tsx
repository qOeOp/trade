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

/** Markdown an Agent wrote. Of more than three lines, it folds to three, its text run together without the headings and
 *  the whole of it behind Show more at the last line's end, which the text runs up to and never under (a float after one
 *  as tall as the lines above it); else it is drawn whole. An unseen copy of the whole, without the gaps between its
 *  blocks, tells which at every width. The folded text holds no chip: focusing one below the third line would scroll it. */
export function FoldedMarkdown({ text }: { text: string }) {
  const [open, setOpen] = useState(false), [tall, setTall] = useState(false), [ref, size] = useSize();
  const blocks = useMemo(() => markdownBlocks(text), [text]), whole = useMemo(() => blocks.map((b, i) => <Drawn key={i} block={b} />), [blocks]);
  const said = blocks.filter((b) => b.kind !== "heading");
  useLayoutEffect(() => { const el = ref.current; if (el) setTall(el.offsetHeight > 3.5 * parseFloat(getComputedStyle(el).lineHeight)); }, [ref, size.width, size.height, whole]);
  const toggle = <TextButton aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "Show less" : "Show more"}</TextButton>;
  return (
    <div className={`relative ${ZH.test(text) ? "leading-zh" : "leading-normal"} wrap-anywhere`}>
      <div aria-hidden className="pointer-events-none invisible absolute inset-x-0 top-0 h-0 overflow-hidden"><div ref={ref}>{whole}</div></div>
      {tall && !open ? <div className="flex"><p className="line-clamp-3 min-w-0 flex-1 before:float-right before:h-[calc(100%-1lh)] before:content-['']">
        <span className="float-right clear-both pl-2">{toggle}</span>{(said.length ? said : blocks).map((b, i) => <Fragment key={i}>{inline(b.text, false)} </Fragment>)}</p></div>
        : <div className="space-y-1.5">{whole}{tall && <div className="-ml-1">{toggle}</div>}</div>}
    </div>
  );
}
