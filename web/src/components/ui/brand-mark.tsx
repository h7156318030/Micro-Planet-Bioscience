import type { OrbGlyph } from "@/lib/orb";

/* The glyphs of the floating ball (atom by default). Each is drawn in a 24 x 24 box in the current text colour, so it takes the
   glyph colour the user picks. Curves and rings are computed here, so their lines stay even at any size. */

function polyline(pts: [number, number][], closed = false): string {
  const d = pts.map(([x, y], i) => `${i === 0 ? "M" : "L"}${x.toFixed(2)} ${y.toFixed(2)}`).join(" ");
  return closed ? `${d} Z` : d;
}

// DNA: a double helix, the back strand dimmer, joined by base pairs.
const DNA_TOP = 1.5;
const DNA_BOTTOM = 22.5;
const DNA_AMP = 4.8;
const DNA_PERIOD = 12;
const DNA_RUNGS = [4.5, 8.6, 12.7, 16.8, 20.5];

function dnaX(y: number, side: 1 | -1): number {
  return 12 + side * DNA_AMP * Math.sin(((y - DNA_TOP) / DNA_PERIOD) * 2 * Math.PI);
}

function dnaStrand(side: 1 | -1): string {
  return polyline(
    Array.from({ length: 61 }, (_, i) => {
      const y = DNA_TOP + ((DNA_BOTTOM - DNA_TOP) * i) / 60;
      return [dnaX(y, side), y] as [number, number];
    }),
  );
}

const DNA_FRONT = dnaStrand(1);
const DNA_BACK = dnaStrand(-1);

// Virus: a round capsid with spikes all round.
const VIRUS_SPIKES = Array.from({ length: 12 }, (_, k) => {
  const a = (k * Math.PI) / 6;
  return {
    x1: 12 + 5.6 * Math.cos(a),
    y1: 12 + 5.6 * Math.sin(a),
    x2: 12 + 9.4 * Math.cos(a),
    y2: 12 + 9.4 * Math.sin(a),
  };
});

// Star: five points that reach the edge of the box, so the star fills the ball.
const STAR_PATH = polyline(
  Array.from({ length: 10 }, (_, i) => {
    const r = i % 2 === 0 ? 11.2 : 5.2;
    const a = ((-90 + i * 36) * Math.PI) / 180;
    return [12 + r * Math.cos(a), 12 + r * Math.sin(a)] as [number, number];
  }),
  true,
);

export function BrandMark({ glyph = "atom", size = 24, className = "" }: { glyph?: OrbGlyph; size?: number; className?: string }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" className={className} aria-hidden="true">
      {glyph === "atom" && (
        <>
          <circle cx="12" cy="12" r="11" fill="currentColor" opacity="0.13" />
          <ellipse cx="12" cy="12" rx="10" ry="3.5" stroke="currentColor" strokeWidth="1.1" opacity="0.85" />
          <ellipse cx="12" cy="12" rx="10" ry="3.5" transform="rotate(60 12 12)" stroke="currentColor" strokeWidth="1.1" opacity="0.85" />
          <ellipse cx="12" cy="12" rx="10" ry="3.5" transform="rotate(120 12 12)" stroke="currentColor" strokeWidth="1.1" opacity="0.85" />
          <circle cx="23" cy="12" r="1.35" fill="currentColor" />
          <circle cx="7.5" cy="2.8" r="1.35" fill="currentColor" />
          <circle cx="6.5" cy="15.6" r="1.35" fill="currentColor" />
          <circle cx="10.4" cy="10.9" r="1.7" fill="currentColor" />
          <circle cx="13.6" cy="10.9" r="1.7" fill="currentColor" />
          <circle cx="12" cy="13.4" r="1.7" fill="currentColor" />
        </>
      )}
      {glyph === "planet" && (
        <>
          <ellipse cx="12" cy="12" rx="11" ry="3.8" transform="rotate(-22 12 12)" stroke="currentColor" strokeWidth="1.3" opacity="0.55" />
          <circle cx="12" cy="12" r="6.6" fill="currentColor" />
          <circle cx="20.6" cy="6.2" r="2.2" fill="currentColor" />
          <circle cx="19.8" cy="5.4" r="0.5" fill="rgb(27 36 49 / 0.8)" />
        </>
      )}
      {glyph === "dna" && (
        <>
          {DNA_RUNGS.map((y) => (
            <g key={y}>
              <line x1={dnaX(y, 1)} y1={y} x2={dnaX(y, -1)} y2={y} stroke="currentColor" strokeWidth="1.2" opacity="0.5" />
              <circle cx={dnaX(y, 1)} cy={y} r="1.25" fill="currentColor" />
              <circle cx={dnaX(y, -1)} cy={y} r="1.25" fill="currentColor" opacity="0.5" />
            </g>
          ))}
          <path d={DNA_BACK} stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" opacity="0.5" />
          <path d={DNA_FRONT} stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" />
        </>
      )}
      {glyph === "virus" && (
        <>
          {VIRUS_SPIKES.map((s, k) => (
            <g key={k}>
              <line x1={s.x1} y1={s.y1} x2={s.x2} y2={s.y2} stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
              <circle cx={s.x2} cy={s.y2} r="1.1" fill="currentColor" />
            </g>
          ))}
          <circle cx="12" cy="12" r="6" fill="currentColor" />
          <circle cx="10" cy="10" r="1.2" fill="rgb(27 36 49 / 0.35)" />
        </>
      )}
      {glyph === "star" && <path d={STAR_PATH} stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" />}
    </svg>
  );
}
