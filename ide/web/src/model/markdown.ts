// The Markdown a line's closing summary is written in, read into blocks: headings, paragraphs and list items (bulleted
// or numbered, nested by indent), with bold, italic and code inside a line. Anything else stays as its own text.

export type Block = { kind: "heading"; text: string } | { kind: "paragraph"; text: string } | { kind: "item"; text: string; mark: string; depth: number };
export type Inline = { kind: "text" | "bold" | "italic" | "code"; text: string };

const HEADING = /^#{1,6}\s+(.*)$/, ITEM = /^(\s*)([-*•]|\d+[.)])\s+(.*)$/;

/** The text's blocks in order, without a title (a first line that is a level-one heading) unless it is all there is. */
export function markdownBlocks(text: string): Block[] {
  const blocks: Block[] = [];
  let fresh = true;
  for (const line of text.trim().replace(/^#\s+.*\n/, "").split("\n")) {
    const heading = HEADING.exec(line), item = ITEM.exec(line), last = blocks.at(-1);
    if (!line.trim()) { fresh = true; continue; }
    if (heading) blocks.push({ kind: "heading", text: heading[1]! });
    else if (item) blocks.push({ kind: "item", text: item[3]!, mark: /\d/.test(item[2]!) ? item[2]! : "•", depth: Math.floor(item[1]!.length / 2) });
    // A line that starts nothing goes on the paragraph or item before it.
    else if (!fresh && last && last.kind !== "heading") last.text += `\n${line.trim()}`;
    else blocks.push({ kind: "paragraph", text: line.trim() });
    fresh = false;
  }
  return blocks;
}

/** A line's spans: `code`, **bold** (which may hold code), *italic* and the text between. */
export const inlines = (text: string): Inline[] => text.split(/(`[^`]+`|\*\*(?=\S)(?:`[^`]*`|[^`])+?(?<=\S)\*\*(?!\*)|\*[^\s*`](?:[^*`\n]*[^\s*`])?\*)/).filter(Boolean).map((s) =>
  /^`[^`]+`$/.test(s) ? { kind: "code", text: s.slice(1, -1) } : /^\*\*\S[\s\S]*\*\*$/.test(s) ? { kind: "bold", text: s.slice(2, -2) } : /^\*[^\s*][^*]*\*$/.test(s) ? { kind: "italic", text: s.slice(1, -1) } : { kind: "text", text: s });
