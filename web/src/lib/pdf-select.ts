/** Selecting words on a page picture: the word nearest the pointer, and the boxes of a run of words, line by line. Positions are in page points. */

export type Word = [number, number, number, number, string, number]; // x0, y0, x1, y1, text, line

/** The word under the pointer, else the nearest one (a word on the same height counts as much nearer than one above or below). -1 when the page has no words. */
export function nearestWord(words: Word[], x: number, y: number): number {
  let best = -1;
  let bestDistance = Infinity;
  for (let i = 0; i < words.length; i++) {
    const [x0, y0, x1, y1] = words[i];
    const dx = x < x0 ? x0 - x : x > x1 ? x - x1 : 0;
    const dy = y < y0 ? y0 - y : y > y1 ? y - y1 : 0;
    const distance = dx + dy * 6;
    if (distance < bestDistance) {
      best = i;
      bestDistance = distance;
      if (distance === 0) break;
    }
  }
  return best;
}

/** One box per line over the words from `a` to `b` (either order), as [x0, y0, x1, y1]. */
export function lineBoxes(words: Word[], a: number, b: number): [number, number, number, number][] {
  const lines = new Map<number, [number, number, number, number]>();
  for (let i = Math.max(0, Math.min(a, b)); i <= Math.min(words.length - 1, Math.max(a, b)); i++) {
    const [x0, y0, x1, y1, , line] = words[i];
    const box = lines.get(line);
    lines.set(line, box ? [Math.min(box[0], x0), Math.min(box[1], y0), Math.max(box[2], x1), Math.max(box[3], y1)] : [x0, y0, x1, y1]);
  }
  return [...lines.values()];
}

export const wordsText = (words: Word[], a: number, b: number) => words.slice(Math.min(a, b), Math.max(a, b) + 1).map((w) => w[4]).join(" ");
