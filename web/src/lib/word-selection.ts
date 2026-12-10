/**
 * Which words of which paragraph the reader selected. The server counts a paragraph's text without its deleted words, so the page does too: text inside
 * elements marked data-del is left out of both the position and the quote.
 */

type Node_ = {
  nodeType: number;
  textContent: string | null;
  childNodes: ArrayLike<Node_>;
  parentNode: Node_ | null;
  getAttribute?: (name: string) => string | null;
};

const deleted = (n: Node_) => n.getAttribute?.("data-del") != null;

/** The paragraph element (the one with data-p) that holds a node, or null. */
export function paragraphOf(node: Node_ | null): Node_ | null {
  let n = node;
  while (n && n.getAttribute?.("data-p") == null) n = n.parentNode;
  return n;
}

/**
 * The visible text of a paragraph before the point (container, offset), as a DOM range gives it: the offset counts characters in a text node, and child nodes in
 * an element. Returns null when the point is not inside the paragraph.
 */
export function visibleOffset(paragraph: Node_, container: Node_, offset: number): number | null {
  let count = 0;
  let found: number | null = null;
  const walk = (n: Node_, hidden: boolean) => {
    if (found !== null) return;
    const out = hidden || deleted(n);
    if (n === container) {
      if (n.nodeType === 3) {
        found = count + (out ? 0 : offset);
        return;
      }
      for (let i = 0; i < n.childNodes.length && i < offset; i++) walk(n.childNodes[i], out);
      found = count;
      return;
    }
    if (n.nodeType === 3) {
      if (!out) count += (n.textContent ?? "").length;
      return;
    }
    for (let i = 0; i < n.childNodes.length; i++) walk(n.childNodes[i], out);
  };
  walk(paragraph, false);
  return found;
}

export function visibleText(paragraph: Node_): string {
  if (deleted(paragraph)) return "";
  if (paragraph.nodeType === 3) return paragraph.textContent ?? "";
  let out = "";
  for (let i = 0; i < paragraph.childNodes.length; i++) out += visibleText(paragraph.childNodes[i]);
  return out;
}

export type Picked = { para: number; start: number; quote: string };

/** The selection as the server needs it, or why it cannot be used ("several": it spans paragraphs; null: nothing is selected in the text). */
export function picked(range: { startContainer: unknown; startOffset: number; endContainer: unknown; endOffset: number; collapsed: boolean }): Picked | "several" | null {
  if (range.collapsed) return null;
  const from = paragraphOf(range.startContainer as Node_);
  const to = paragraphOf(range.endContainer as Node_);
  if (!from || !to) return null;
  if (from !== to) return "several";
  const start = visibleOffset(from, range.startContainer as Node_, range.startOffset);
  const end = visibleOffset(from, range.endContainer as Node_, range.endOffset);
  if (start === null || end === null || end <= start) return null;
  const quote = visibleText(from).slice(start, end);
  return quote.trim() ? { para: Number(from.getAttribute?.("data-p")), start, quote } : null;
}
