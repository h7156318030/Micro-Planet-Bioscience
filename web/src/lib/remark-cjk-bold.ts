/** Bold that Chinese punctuation breaks. CommonMark does not close "**标题。**正文": the closing ** follows punctuation and is followed by a letter, so the stars are shown as
 *  written. This pairs the stars the parser left as text and makes them bold. Only pairs that touch Chinese text or full-width punctuation are taken, so "2**10 和 3**5" and
 *  code stay as they are. Pure, so web/tests can run it. */

export type MdNode = { type: string; value?: string; children?: MdNode[] };

const CJK = /[　-〿㐀-鿿豈-﫿＀-￯‘’“”]/;
const SPACE = /\s/;

type Piece = { node: MdNode } | { stars: true; before: string; after: string };

/** The first or last character a node shows (a link or italics between the stars counts by its own text). */
function edge(node: MdNode | undefined, end: boolean): string {
  if (!node) return "";
  if (node.value !== undefined) return end ? node.value.slice(-1) : node.value.slice(0, 1);
  const kids = node.children ?? [];
  return edge(kids[end ? kids.length - 1 : 0], end);
}

function pairStars(children: MdNode[]): MdNode[] {
  const pieces: Piece[] = [];
  children.forEach((child, at) => {
    if (child.type !== "text" || !child.value?.includes("**")) {
      pieces.push({ node: child });
      return;
    }
    const parts = child.value.split(/(?<!\*)\*\*(?!\*)/);
    parts.forEach((part, i) => {
      if (i > 0) {
        const before = parts[i - 1].slice(-1) || (i === 1 ? edge(children[at - 1], true) : "*");
        const after = part.slice(0, 1) || (i === parts.length - 1 ? edge(children[at + 1], false) : "*");
        pieces.push({ stars: true, before, after });
      }
      if (part) pieces.push({ node: { type: "text", value: part } });
    });
  });

  const out: MdNode[] = [];
  for (let i = 0; i < pieces.length; i++) {
    const open = pieces[i];
    if ("node" in open) {
      out.push(open.node);
      continue;
    }
    let close = -1;
    if (open.after && !SPACE.test(open.after)) {
      for (let j = i + 1; j < pieces.length; j++) {
        const p = pieces[j];
        if (!("stars" in p)) continue;
        if (p.before && !SPACE.test(p.before) && j > i + 1 && [open.before, open.after, p.before, p.after].some((c) => CJK.test(c))) close = j;
        break;
      }
    }
    if (close < 0) {
      out.push({ type: "text", value: "**" });
      continue;
    }
    out.push({ type: "strong", children: pieces.slice(i + 1, close).map((p) => ("node" in p ? p.node : { type: "text", value: "**" })) });
    i = close;
  }
  return out;
}

/** Walks the tree and repairs each run of inline content. */
export function repairCjkBold(node: MdNode): void {
  if (!node.children || node.type === "code" || node.type === "inlineCode" || node.type === "math" || node.type === "inlineMath") return;
  for (const child of node.children) repairCjkBold(child);
  if (node.children.some((c) => c.type === "text" && c.value?.includes("**"))) node.children = pairStars(node.children);
}

export default function remarkCjkBold() {
  return (tree: unknown) => repairCjkBold(tree as MdNode);
}
