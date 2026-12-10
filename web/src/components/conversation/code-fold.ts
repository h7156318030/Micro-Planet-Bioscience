/** N1: when a code block is folded. Long code shows its first lines and a "Show all" button (the same rule as the raw output
 *  in events.tsx). A folded block does not scroll; an opened one scrolls inside itself. Kept apart from the React component so the
 *  rule is tested without a browser (tests/code-fold.test.mts). */
export const CODE_CLAMP_LINES = 12;
export const CODE_CLAMP_CHARS = 1200;

export function foldInfo(code: string, clampLines = CODE_CLAMP_LINES): { lines: number; long: boolean } {
  const lines = code.split(/\r?\n/).length;
  return { lines, long: lines > clampLines || code.length > CODE_CLAMP_CHARS };
}
