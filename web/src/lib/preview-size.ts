/** The size of the file preview window: what it may be, how a step changes it, and how it is kept between visits. Pure functions, so they can be tested. */

export type Size = { w: number; h: number };

export const MIN_SIZE: Size = { w: 360, h: 280 };
/** The space kept around the window so that its edges (and the dark backdrop to click) stay visible. */
export const MARGIN = 16;
/** What a press of the smaller / larger button multiplies the window by. */
export const STEP = 1.18;
export const STORAGE_KEY = "biomni.previewSize";

/** The window kept inside the screen: never smaller than the minimum, never larger than the screen less the margin. */
export function clampSize(size: Size, screen: Size): Size {
  const maxW = Math.max(MIN_SIZE.w, screen.w - 2 * MARGIN);
  const maxH = Math.max(MIN_SIZE.h, screen.h - 2 * MARGIN);
  return {
    w: Math.round(Math.min(Math.max(size.w, MIN_SIZE.w), maxW)),
    h: Math.round(Math.min(Math.max(size.h, MIN_SIZE.h), maxH)),
  };
}

/** The window one step larger (direction 1) or smaller (-1) than `from`, kept inside the screen. */
export function stepSize(from: Size, direction: 1 | -1, screen: Size): Size {
  const f = direction > 0 ? STEP : 1 / STEP;
  return clampSize({ w: from.w * f, h: from.h * f }, screen);
}

/** The window after the bottom-right corner was dragged by (dx, dy). The window is centred on the screen, so its edges move by half of what the corner moves: twice the distance keeps the
 *  corner under the pointer. */
export function dragSize(from: Size, dx: number, dy: number, screen: Size): Size {
  return clampSize({ w: from.w + 2 * dx, h: from.h + 2 * dy }, screen);
}

/** What was kept: a size, or null for anything that is not one (nothing kept, a damaged value). */
export function parseSize(raw: string | null | undefined): Size | null {
  if (!raw) return null;
  try {
    const v = JSON.parse(raw) as Partial<Size>;
    if (typeof v?.w === "number" && typeof v?.h === "number" && Number.isFinite(v.w) && Number.isFinite(v.h) && v.w > 0 && v.h > 0) return { w: v.w, h: v.h };
  } catch {
    // a damaged value is the same as none
  }
  return null;
}
