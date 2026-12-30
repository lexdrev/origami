// SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
// SPDX-License-Identifier: GPL-3.0-or-later

import { useId } from "react";
import type { ReactNode } from "react";

// The title row dressed for New Year: a hat on the fox, a garland under the name and a folded-paper
// fir beside it. The lights of one group share one svg that fades as a whole, so nothing is painted
// again while they glow, and fade in steps: a new opacity in every frame of the 120 Hz screen took
// 1.1 W on the ROG Xbox Ally X with the panel open, the steps take 0.3 W.

type Point = readonly [number, number];

const RED = "#ff4b45";
const GOLD = "#ffd23f";
const BLUE = "#4aa8ff";
const GREEN = "#3fdc84";
const WARM = "#ffb020";

/** An id for a gradient that no other copy of the title has: Decky's row and ORIGAMI's tab both show one. */
function useGradientId(): string {
  return `og-ny-${useId().replace(/\W/g, "")}`;
}

function onCurve([a, b, c]: readonly [Point, Point, Point], t: number): Point {
  const at = (axis: 0 | 1) => (1 - t) ** 2 * a[axis] + 2 * (1 - t) * t * b[axis] + t ** 2 * c[axis];
  return [at(0), at(1)];
}

function polygon(points: readonly Point[]): string {
  return points.map(([x, y]) => `${x.toFixed(2)},${y.toFixed(2)}`).join(" ");
}

function Halo({ id, colour }: { id: string; colour: string }) {
  return (
    <radialGradient id={id}>
      <stop offset="0" stopColor={colour} stopOpacity="0.75" />
      <stop offset="1" stopColor={colour} stopOpacity="0" />
    </radialGradient>
  );
}

/** Drawn over the fox, in its own units; the hat stands above the fox's box. */
export function SantaHat() {
  const cloth = useGradientId();
  return (
    <svg className="og-hat" viewBox="0 0 100 100" aria-hidden="true">
      <linearGradient id={cloth} x1="0" y1="0" x2="1" y2="1">
        <stop offset="0" stopColor="#ff5148" />
        <stop offset="1" stopColor="#b8181c" />
      </linearGradient>
      <path d="M27 27C29 8 40-17 59-20C75-22.5 88-13 88 1C81-7 73-8 67-5C72 6 74 16 74 27Z" fill={`url(#${cloth})`} />
      <path d="M67-5C62-3 59 2 58 8" fill="none" stroke="#8f1216" strokeWidth="2.2" strokeLinecap="round" opacity="0.7" />
      <circle cx="88" cy="5" r="8" fill="#fff" />
      <circle cx="86" cy="3" r="4" fill="#e9f0f7" />
      <rect x="20" y="21" width="61" height="13.5" rx="6.7" fill="#fff" />
      <path d="M25 31.5h50" stroke="#cfdae6" strokeWidth="2.4" strokeLinecap="round" />
    </svg>
  );
}

const SAGS = [0, 1, 2, 3].map((sag): [Point, Point, Point] => {
  const left = 1 + 24.5 * sag;
  return [
    [left, 1],
    [left + 12.25, 7],
    [left + 24.5, 1],
  ];
});
const WIRE = SAGS.map(([a, b, c]) => `M${a.join(" ")}Q${b.join(" ")} ${c.join(" ")}`).join("");
const BULB_COLOURS = [RED, GOLD, BLUE, GREEN];
const BULBS = SAGS.flatMap((sag) => [0.18, 0.5, 0.82].map((t) => onCurve(sag, t))).map(([x, y], index) => ({
  x,
  y: y + 2.05,
  colour: index % BULB_COLOURS.length,
}));

/** Every other bulb is lit, then the ones between them. It hangs under the word it is put in. */
export function Garland() {
  const halo = useGradientId();
  return (
    <span className="og-garland" aria-hidden="true">
      <svg viewBox="0 0 100 10">
        <path d={WIRE} fill="none" stroke="#4d7a5d" strokeWidth="0.9" strokeLinecap="round" />
        {BULBS.map(({ x, y, colour }) => (
          <ellipse key={x} cx={x} cy={y} rx="1.55" ry="2.05" fill={BULB_COLOURS[colour]} opacity="0.32" />
        ))}
      </svg>
      {[0, 1].map((group) => (
        <svg key={group} className="og-garland__lit" viewBox="0 0 100 10">
          {BULB_COLOURS.map((colour, index) => (
            <Halo key={colour} id={`${halo}-${group}-${index}`} colour={colour} />
          ))}
          {BULBS.filter((_, index) => index % 2 === group).map(({ x, y, colour }) => (
            <g key={x}>
              <circle cx={x} cy={y} r="5.2" fill={`url(#${halo}-${group}-${colour})`} />
              <ellipse cx={x} cy={y} rx="1.55" ry="2.05" fill={BULB_COLOURS[colour]} />
              <circle cx={x - 0.45} cy={y - 0.6} r="0.5" fill="#fff" opacity="0.85" />
            </g>
          ))}
        </svg>
      ))}
    </span>
  );
}

// The fir stands in a box of 28 by 41.4 with its trunk on the axis x = 14.
const FIR_VIEW = "0 -4.6 28 41.4";
const FIR_GREENS = ["#5fd394", "#2b9a5b", "#3fb574", "#125a33"];
/** Apex, half width and base of a tier, from the lowest: each one hangs over the tier below. */
const FIR_TIERS = [
  { apex: 12, half: 12.2, base: 31.4 },
  { apex: 6.6, half: 8.9, base: 21.4 },
  { apex: 1.6, half: 5.8, base: 12.2 },
].map(({ apex, half, base }) => {
  const hem: Point[] = [
    [14 - half, base],
    [14 - half / 2, base + 1.6],
    [14, base + 0.5],
    [14 + half / 2, base + 1.6],
    [14 + half, base],
  ];
  return { top: [14, apex] as Point, hem };
});
/** The string of lights lies on the folds, once across each tier. */
const FIR_STRINGS: [Point, Point, Point][] = [
  [[3.7, 28.2], [12.6, 30.4], [23.6, 25.4]],
  [[6.8, 18.9], [13.4, 20.6], [20.4, 16.8]],
  [[9.5, 10.1], [13.4, 11.4], [17.4, 8.6]],
];
/** Lights in three groups that fade out of step. */
const FIR_LIGHTS: Point[][] = [
  [[3.7, 28.2], [23.6, 25.4], [20.4, 16.8]],
  [[9.57, 29.65], [6.8, 18.9], [17.4, 8.6]],
  [[16.12, 28.8], [13.4, 20.6], [9.5, 10.1]],
];
const GEMS = [
  { x: 9.4, y: 25, r: 1.75 },
  { x: 17.8, y: 23.6, r: 1.75 },
  { x: 20.3, y: 29.2, r: 1.75 },
  { x: 10.6, y: 16.2, r: 1.6 },
  { x: 17, y: 14.2, r: 1.5 },
];
const GEM_REDS = ["#ff5a4e", "#c9211f", "#8f1518", "#a81a1b", "#e23a36", "#ff8a7d"];
const STAR: Point = [14, 0.6];
const STAR_RAYS = [4.9, 1.5, 3.6, 1.5, 4.9, 1.5, 3.6, 1.5];
const STAR_GOLDS = ["#e09a12", "#ffd23f", "#b87506", "#e8a51c", "#ffd23f", "#e09a12", "#ffe28a", "#fff0b8"];

/** The faces between neighbouring rays of a folded shape, each in its own tone. */
function Facets({ centre, rays, tones }: { centre: Point; rays: number[]; tones: string[] }) {
  const tips = rays.map((ray, index): Point => {
    const angle = (2 * Math.PI * index) / rays.length;
    return [centre[0] + ray * Math.sin(angle), centre[1] - ray * Math.cos(angle)];
  });
  return tones.map((tone, index) => {
    const face = [centre, ...tips.slice(index, index + 2), ...(index === tips.length - 1 ? tips.slice(0, 1) : [])];
    return <polygon key={index} points={polygon(face)} fill={tone} />;
  });
}

function FirLayer({ glow, children }: { glow?: number; children: ReactNode }) {
  return (
    <svg className={glow === undefined ? undefined : `og-fir__lit og-fir__lit--${glow}`} viewBox={FIR_VIEW}>
      {children}
    </svg>
  );
}

export function PaperFir() {
  const halo = useGradientId();
  return (
    <span className="og-fir" aria-hidden="true">
      <FirLayer>
        <polygon points="12.2,31 14,31 14,36.4 12.6,36.4" fill="#94643a" />
        <polygon points="14,31 15.8,31 15.4,36.4 14,36.4" fill="#5f3d20" />
        {FIR_TIERS.map(({ top, hem }) => (
          <g key={top[1]}>
            {FIR_GREENS.map((green, index) => (
              <polygon key={green} points={polygon([top, ...hem.slice(index, index + 2)])} fill={green} />
            ))}
            <polyline points={polygon(hem)} fill="none" stroke="#0b3a21" strokeWidth="0.5" strokeLinejoin="round" />
          </g>
        ))}
        {FIR_STRINGS.map((string) => (
          <polyline
            key={polygon(string)}
            points={polygon(string)}
            fill="none"
            stroke="#d9b765"
            strokeWidth="0.6"
            strokeLinejoin="round"
            opacity="0.9"
          />
        ))}
        {GEMS.map(({ x, y, r }) => (
          <Facets key={x} centre={[x, y]} rays={GEM_REDS.map(() => r)} tones={GEM_REDS} />
        ))}
        {FIR_LIGHTS.flat().map(([x, y]) => (
          <circle key={x} cx={x} cy={y} r="0.86" fill="#8a6420" />
        ))}
        <Facets centre={STAR} rays={STAR_RAYS} tones={STAR_GOLDS} />
      </FirLayer>
      {FIR_LIGHTS.map((lights, group) => (
        <FirLayer key={group} glow={group}>
          <Halo id={`${halo}-${group}`} colour={WARM} />
          {lights.map(([x, y]) => (
            <g key={x}>
              <circle cx={x} cy={y} r="3.9" fill={`url(#${halo}-${group})`} />
              <circle cx={x} cy={y} r="1.04" fill="#fff0c4" />
            </g>
          ))}
        </FirLayer>
      ))}
    </span>
  );
}

export const newYearStyles = `
.og-plugin-title__icon, .og-plugin-title__name { position: relative; }
.og-hat { position: absolute; inset: 0; overflow: visible; }
.og-garland { position: absolute; left: 0; top: 25px; width: 100%; aspect-ratio: 10; pointer-events: none; }
/* Its star reaches the top edge of the panel, where Steam clips; its foot stands level with the garland. */
.og-fir { position: relative; flex-shrink: 0; width: 28px; height: 41.4px; margin: -5.8px 0 -7.6px 2px; }
.og-garland svg, .og-fir svg { position: absolute; inset: 0; width: 100%; height: 100%; overflow: visible; }
.og-garland__lit { animation: og-garland-swap 5s steps(8) infinite; }
.og-garland__lit:last-child { animation-delay: -2.5s; }
.og-fir__lit { animation: og-fir-twinkle 4.6s steps(14) infinite; }
.og-fir__lit--1 { animation-duration: 5.5s; animation-delay: -2s; }
.og-fir__lit--2 { animation-duration: 6.3s; animation-delay: -4s; }
@keyframes og-garland-swap { 0%, 40% { opacity: 1; } 52%, 90% { opacity: 0; } 100% { opacity: 1; } }
@keyframes og-fir-twinkle { 0%, 100% { opacity: 1; } 50% { opacity: 0.12; } }
@media (prefers-reduced-motion: reduce) { .og-garland__lit, .og-fir__lit { animation: none; } }
`;
