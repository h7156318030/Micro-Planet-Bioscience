/** A spot on a figure, marked by the reader (2026-11-13). It is kept in the comment's quote as plain coordinates, so the agent can
 *  read where the reader pointed and find the matching part of the code that drew the figure. Coordinates are percentages of the
 *  picture's width and height, from its top-left corner. */
export type Spot = { x: number; y: number };

const FORMAT = /^spot x=(\d+(?:\.\d+)?)% y=(\d+(?:\.\d+)?)%$/;

/** The quote text for a spot, e.g. "spot x=32.5% y=58%". Values are clamped to the picture and rounded to 0.1%. */
export function spotQuote({ x, y }: Spot): string {
  const clamp = (v: number) => Math.min(100, Math.max(0, Math.round(v * 10) / 10));
  return `spot x=${clamp(x)}% y=${clamp(y)}%`;
}

/** The spot a comment's quote carries, or null for an ordinary quote. */
export function parseSpot(quote: string): Spot | null {
  const m = FORMAT.exec(quote.trim());
  return m ? { x: Number(m[1]), y: Number(m[2]) } : null;
}

/** The spot under a click on a picture: the click's position relative to the picture's box, as percentages. */
export function spotFromClick(clientX: number, clientY: number, box: { left: number; top: number; width: number; height: number }): Spot | null {
  if (box.width <= 0 || box.height <= 0) return null;
  return { x: ((clientX - box.left) / box.width) * 100, y: ((clientY - box.top) / box.height) * 100 };
}
