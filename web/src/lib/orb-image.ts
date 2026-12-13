import { ORB_BACKGROUNDS, ORB_GLYPH_COLORS, type OrbStyle } from "@/lib/orb";

/** The floating ball on the desktop (biomni_ui/companion.py) is a window of its own, outside the browser; it cannot draw the page's CSS. So the page draws the ball as a
 *  picture, the same one the user sees (shape, colours, and the glyph taken from the ball on screen), and sends it to the backend, which keeps it for the desktop ball. */
const SIZE = 168; // 3 x the 56-pixel ball: sharp on a high-resolution screen, scaled down by the desktop ball

function shapePath(ctx: CanvasRenderingContext2D, shape: OrbStyle["shape"], s: number) {
  ctx.beginPath();
  if (shape === "hexagon") {
    for (const [x, y] of [[0.25, 0.06], [0.75, 0.06], [1, 0.5], [0.75, 0.94], [0.25, 0.94], [0, 0.5]]) ctx.lineTo(x * s, y * s);
  } else if (shape === "diamond") {
    for (const [x, y] of [[0.5, 0], [1, 0.5], [0.5, 1], [0, 0.5]]) ctx.lineTo(x * s, y * s);
  } else if (shape === "rounded") {
    ctx.roundRect(0, 0, s, s, s * 0.26);
  } else {
    ctx.arc(s / 2, s / 2, s / 2, 0, Math.PI * 2);
  }
  ctx.closePath();
}

/** The ball as a PNG data URL. `svg` is the glyph drawn in the ball on the page (its own paths are reused, so a new glyph needs nothing here). */
export async function orbPng(style: OrbStyle, svg: SVGSVGElement | null): Promise<string> {
  const canvas = document.createElement("canvas");
  canvas.width = SIZE;
  canvas.height = SIZE;
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("no canvas");
  const bg = ORB_BACKGROUNDS.find((b) => b.id === style.background) ?? ORB_BACKGROUNDS[0];
  const glyph = ORB_GLYPH_COLORS.find((g) => g.id === style.glyphColor) ?? ORB_GLYPH_COLORS[0];
  // the page's gradient: radial-gradient(120% 120% at 28% 18%, a 0%, b 46%, c 100%)
  const fill = ctx.createRadialGradient(SIZE * 0.28, SIZE * 0.18, 0, SIZE * 0.28, SIZE * 0.18, SIZE * 1.2);
  fill.addColorStop(0, bg.a);
  fill.addColorStop(0.46, bg.b);
  fill.addColorStop(1, bg.c);
  shapePath(ctx, style.shape, SIZE);
  ctx.fillStyle = fill;
  ctx.fill();
  if (svg) {
    const g = Math.round((SIZE * (style.glyph === "star" ? 41 : 50)) / 61);
    const clone = svg.cloneNode(true) as SVGSVGElement;
    clone.setAttribute("width", String(g));
    clone.setAttribute("height", String(g));
    clone.setAttribute("xmlns", "http://www.w3.org/2000/svg");
    const xml = new XMLSerializer().serializeToString(clone).replace(/currentColor/g, glyph.hex);
    const url = URL.createObjectURL(new Blob([xml], { type: "image/svg+xml" }));
    try {
      const img = new Image();
      await new Promise<void>((resolve, reject) => {
        img.onload = () => resolve();
        img.onerror = () => reject(new Error("glyph"));
        img.src = url;
      });
      ctx.drawImage(img, (SIZE - g) / 2, (SIZE - g) / 2, g, g);
    } finally {
      URL.revokeObjectURL(url);
    }
  }
  return canvas.toDataURL("image/png");
}
