// SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
// SPDX-License-Identifier: GPL-3.0-or-later

import { MONO, SANS, fontFaces } from "./fonts";
import { newYearStyles } from "./newYear";

// Style B2 at the real panel size: the Decky plugin area is 300 px wide and has no side
// padding of its own. Amber on graphite, 2 px corners, labels in spaced capitals,
// numbers in mono. Focus is drawn with the og-focused class that Focusable sets.

const tokens = `
  --og-panel: #0f1216;
  --og-surface: #13171c;
  --og-divider: #222831;
  --og-border: #2b333d;
  --og-track: #1f252d;
  --og-text: #e8edf2;
  --og-text-soft: #c9d1da;
  --og-muted: #8d98a5;
  --og-dim: #5c6672;
  --og-accent: #ffb020;
  --og-accent-focus: rgba(255, 176, 32, 0.1);
  --og-danger: #ff6b4a;
  --og-danger-text: #ff8a70;
  --og-danger-wash: rgba(255, 107, 74, 0.07);
  --og-danger-line: #7a3a2e;
  --og-sans: "${SANS}", system-ui, sans-serif;
  --og-mono: "${MONO}", ui-monospace, monospace;
`;

export const styles = `
${fontFaces}

.og-root, .og-plugin-title {
  ${tokens}
}

.og-root *, .og-root *::before, .og-root *::after { box-sizing: border-box; }
/* Steam gives every b its own font; a value keeps the font of the line it stands in. */
.og-root b { font-family: inherit; }
/* Chinese breaks between any two characters: keeps the last one from standing alone on its line. */
.og-root:lang(zh) { text-wrap: pretty; }
/* Not for names of games: to even out two lines it would cut one at its hyphen. */
.og-root:lang(zh) :is(.og-header__title, .og-row__title, .og-list__item) { text-wrap: wrap; }

/* The panel's scrollbar (ui/scrollbar.tsx): placed over the panel's right edge, it takes no space. */
.og-scrollbar-anchor { display: none; }
.og-scrollbar { position: fixed; z-index: 1; width: 3px; border-radius: 2px; background: var(--og-track); pointer-events: none; }
.og-scrollbar__thumb { position: absolute; right: 0; left: 0; border-radius: 2px; background: var(--og-dim); }

.og-root {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 0 16px 16px;
  color: var(--og-text);
  font-family: var(--og-sans);
  line-height: 1.3;
  font-size: 12px;
}

.og-screen { display: flex; flex-direction: column; gap: 10px; }

/* ORIGAMI's own tab: Steam's title row laid out like Decky's, and the same gap under it. */
.og-tab-title { display: flex; position: sticky; top: 0; padding-right: 16px; }

/* Fox and name in the title row; flex 0.9 is what Decky gives a plugin name there. */
.og-plugin-title { display: flex; flex: 0.9; align-items: center; gap: 10px; }
.og-plugin-title__icon { display: flex; color: var(--og-accent); }
${newYearStyles}
.og-tab-content { padding-top: 16px; }

/* Decky's tab puts the plugin in a box as tall as the panel under its title row, and Steam scrolled the
   panel into the 43 px left below the screen whenever the focus came to the bottom row. Sized to ORIGAMI,
   the panel scrolls only as far as the screen goes, as in ORIGAMI's own tab. */
:has(> .og-root) { height: auto !important; }

.og-header {
  display: flex;
  align-items: center;
  gap: 10px;
  padding-bottom: 10px;
  border-bottom: 1px solid var(--og-divider);
}
.og-header__icon { display: flex; color: var(--og-accent); }
.og-header__titles { display: flex; flex-direction: column; gap: 3px; flex-grow: 1; min-width: 0; }
.og-header__title { font-size: 14px; font-weight: 700; letter-spacing: 0.1em; text-transform: uppercase; }
.og-header__subtitle { color: var(--og-muted); font: 500 10px/1.35 var(--og-mono); text-transform: uppercase; }
.og-header__update { color: var(--og-accent); font: 500 10px/1.35 var(--og-mono); text-transform: uppercase; }

.og-icon-button {
  position: relative;
  display: flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 40px;
  height: 40px;
  border: 1px solid var(--og-border);
  border-radius: 2px;
  background: var(--og-surface);
  color: var(--og-text);
}
/* An amber dot in the corner: what the button opens has a step waiting, such as an update. */
.og-icon-button__dot {
  position: absolute;
  top: 5px;
  right: 5px;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--og-accent);
}
.og-icon-button.og-focused {
  border-color: var(--og-accent);
  background: var(--og-accent-focus);
  color: var(--og-accent);
}

/* Low tiles: the value stands beside the icon, so four rows are less than a row taller than the panel. */
.og-tiles { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 6px; }
.og-tile {
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 5px;
  min-height: 87px;
  padding: 8px 10px;
  border: 1px solid var(--og-border);
  border-radius: 2px;
  background: var(--og-surface);
}
/* Red things on the tile's screen: a red frame, and their number in the arrow's place; focused, the frame is amber. */
.og-tile--problem { border-color: var(--og-danger-line); }
.og-tile.og-focused { border-color: var(--og-accent); }
.og-tile__problems {
  position: absolute;
  top: 9px;
  right: 8px;
  display: flex;
  align-items: center;
  gap: 3px;
  color: var(--og-danger-text);
  font: 700 11px var(--og-mono);
}
.og-tile__problems svg { color: var(--og-danger); }
.og-tile__chevron { position: absolute; top: 8px; right: 6px; display: flex; color: var(--og-dim); }
.og-tile.og-focused .og-tile__chevron { color: var(--og-accent); }
.og-tile__head { display: flex; align-items: center; gap: 7px; height: 24px; }
.og-tile__icon { display: flex; color: var(--og-accent); }
.og-tile__name {
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.02em;
  text-transform: uppercase;
  white-space: nowrap;
}
.og-tile__value { font-family: var(--og-mono); font-weight: 700; text-transform: uppercase; white-space: nowrap; }
.og-tile__sub {
  margin-top: -2px;
  color: var(--og-muted);
  font: 500 9px/1.3 var(--og-mono);
  text-transform: uppercase;
  /* Its words stay whole: Chinese would otherwise break between any two characters. */
  word-break: keep-all;
}

.og-section-label {
  margin-top: 2px;
  margin-bottom: -4px;
  color: var(--og-muted);
  font: 700 10px var(--og-mono);
  letter-spacing: 0.08em;
  text-transform: uppercase;
}

/* Choices are one framed strip of cells (draft A); a button beside it, such as a test, is one cell wide. */
.og-choices { display: flex; gap: 6px; }
.og-choices > * { flex: 1 1 0; min-width: 0; }
.og-strip {
  display: grid;
  grid-auto-columns: minmax(0, 1fr);
  grid-auto-flow: column;
  overflow: hidden;
  border: 1px solid var(--og-border);
  border-radius: 2px;
  background: var(--og-surface);
}
.og-choice {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 36px;
  padding: 0 4px;
  border: 1px solid var(--og-border);
  border-radius: 2px;
  background: var(--og-surface);
  color: var(--og-muted);
  font-size: 10px;
  font-weight: 700;
  letter-spacing: 0.04em;
  text-align: center;
  text-transform: uppercase;
}
.og-choice--two-lines { flex-direction: column; gap: 2px; height: 46px; }
.og-choice__label { max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.og-choice__detail { font: 500 10px var(--og-mono); letter-spacing: 0; }
.og-choice--static { pointer-events: none; }
.og-choice.og-choice--action { gap: 6px; border-style: dashed; border-color: var(--og-dim); background: transparent; color: var(--og-text); }
.og-choice.og-focused { border-color: var(--og-accent); color: var(--og-text); }
.og-strip .og-choice { height: 34px; border: 0; border-left: 1px solid var(--og-border); border-radius: 0; background: transparent; }
.og-strip .og-choice:first-child { border-left: 0; }
.og-strip .og-choice--two-lines { height: 44px; }
/* Narrow cells keep only a hairline of padding, as in the mockups: СИСТЕМА needs 44 of a 49 px cell. */
.og-strip--dense .og-choice { padding: 0 2px; font-size: 9px; letter-spacing: 0.02em; }
.og-strip .og-choice.og-focused { box-shadow: inset 0 0 0 2px var(--og-accent); }
.og-strip .og-choice--selected { background: rgba(255, 176, 32, 0.12); color: var(--og-accent); box-shadow: inset 0 -2px 0 var(--og-accent); }
.og-strip .og-choice--selected.og-focused { box-shadow: inset 0 0 0 2px var(--og-accent); }

.og-row {
  position: relative;
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 10px 34px 10px 10px;
  border: 1px solid var(--og-border);
  border-radius: 2px;
  background: var(--og-surface);
}
.og-row.og-focused { border-color: var(--og-accent); }
.og-row__title { font-size: 11px; font-weight: 700; letter-spacing: 0.06em; text-transform: uppercase; }
.og-row__sub { color: var(--og-muted); font: 500 10px/1.35 var(--og-mono); text-transform: uppercase; }
.og-row__note { color: var(--og-muted); font: 500 10px/1.35 var(--og-mono); text-transform: uppercase; }
/* What works right now, in the running game. */
.og-row__sub--live { color: var(--og-accent); }
.og-row__count { margin-left: 8px; color: var(--og-accent); font: 700 11px var(--og-mono); }
.og-row__figure { color: var(--og-accent); font-weight: 700; }
.og-badge {
  display: inline-block;
  padding: 1px 4px;
  background: var(--og-muted);
  color: var(--og-panel);
  font: 500 10px var(--og-mono);
  letter-spacing: 0;
  white-space: nowrap;
}
/* Beside the title, and under its first letter where the line has no room. */
:is(.og-card__title, .og-row__title):has(.og-badge) { display: flex; flex-wrap: wrap; align-items: baseline; gap: 2px 8px; }
.og-row__chevron { position: absolute; top: 50%; right: 10px; display: flex; margin-top: -8px; color: var(--og-dim); }
.og-row.og-focused .og-row__chevron { color: var(--og-accent); }

.og-toggle { padding-right: 58px; }
.og-row__note--danger { color: var(--og-danger-text); }
/* A list that folds: its chevron points down while folded and up while open. */
.og-fold .og-row__chevron { transform: rotate(90deg); }
.og-fold--open .og-row__chevron { transform: rotate(-90deg); }
.og-check { padding-right: 40px; }
.og-check__box {
  position: absolute;
  top: 50%;
  right: 10px;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 18px;
  height: 18px;
  margin-top: -9px;
  border: 1px solid var(--og-border);
  background: var(--og-track);
  color: #14100a;
}
.og-check__box--on { border-color: var(--og-accent); background: var(--og-accent); }
.og-check.og-focused .og-check__box { box-shadow: 0 0 0 2px var(--og-surface), 0 0 0 4px var(--og-accent); }
.og-row--problem { border-color: var(--og-danger-line); }
.og-row--problem .og-row__sub { display: flex; align-items: flex-start; gap: 6px; color: var(--og-danger-text); }
.og-row--problem .og-row__sub svg { flex-shrink: 0; margin-top: 1px; color: var(--og-danger); }
.og-switch {
  position: absolute;
  top: 50%;
  right: 10px;
  width: 38px;
  height: 20px;
  margin-top: -10px;
  border: 1px solid var(--og-border);
  background: var(--og-track);
}
.og-switch__knob { position: absolute; top: 2px; left: 2px; width: 14px; height: 14px; background: var(--og-dim); }
.og-switch--on { border-color: var(--og-accent); background: rgba(255, 176, 32, 0.18); }
.og-switch--on .og-switch__knob { left: 20px; background: var(--og-accent); }

.og-card {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 10px;
  border: 1px solid var(--og-border);
  border-radius: 2px;
  background: var(--og-surface);
}
.og-card--problem { border-color: var(--og-danger-line); }
.og-card--problem .og-card__subtitle { display: flex; align-items: flex-start; gap: 6px; color: var(--og-danger-text); }
.og-card--problem .og-card__subtitle svg { flex-shrink: 0; margin-top: 1px; color: var(--og-danger); }
.og-card:has(.og-focused) { border-color: var(--og-accent); }
.og-card__head { display: flex; align-items: baseline; justify-content: space-between; gap: 8px; }
.og-card__titles { display: flex; flex-direction: column; gap: 4px; min-width: 0; }
.og-card__subtitle { color: var(--og-muted); font: 500 10px/1.35 var(--og-mono); text-transform: uppercase; }
/* After the plain subtitle, which it recolours: a step on offer, such as an update. */
.og-card__subtitle--offer { color: var(--og-accent); }
/* Something that did not work, such as a download. */
.og-card__subtitle--failed { color: var(--og-danger-text); }
.og-card__text { color: var(--og-text-soft); font-size: 11px; line-height: 1.45; }
.og-card__value { color: var(--og-accent); font: 700 17px var(--og-mono); }
.og-card__label { color: var(--og-muted); font: 700 10px var(--og-mono); letter-spacing: 0.08em; text-transform: uppercase; }
/* A switch in the card head: the card frame shows the focus is inside, a ring that it is on the switch. */
.og-card__head--switch { align-items: center; }
.og-card__head--switch .og-switch { position: relative; top: auto; right: auto; flex-shrink: 0; margin-top: 0; }
/* Focused, a switch rings itself as well as its frame, in a card's head and in a row of its own. */
.og-card__head--switch.og-focused .og-switch,
.og-toggle.og-focused .og-switch { box-shadow: 0 0 0 2px var(--og-surface), 0 0 0 4px var(--og-accent); }
.og-card__divider { height: 1px; margin: 2px -10px; background: var(--og-divider); }
.og-card__title { font-size: 11px; font-weight: 700; letter-spacing: 0.06em; text-transform: uppercase; }
/* Quieter than the label above it: in the same grey and size, the label read as the note's first line. */
.og-card__hint { margin-top: -2px; color: var(--og-dim); font: 500 9px/1.35 var(--og-mono); text-transform: uppercase; }
.og-card__aside { color: var(--og-muted); font: 500 10px var(--og-mono); text-transform: uppercase; white-space: nowrap; }
.og-card__value { color: var(--og-accent); font: 700 20px/1 var(--og-mono); }
.og-card .og-strip, .og-card .og-row { background: var(--og-panel); }

.og-rings { display: flex; justify-content: center; gap: 40px; }
.og-ring { display: flex; flex-direction: column; align-items: center; gap: 6px; }
.og-ring__face { position: relative; width: 64px; height: 64px; }
.og-ring__face > span { position: absolute; border-radius: 50%; }
.og-ring__light { inset: 0; }
.og-ring__gap { inset: 5px; background: var(--og-surface); }
.og-ring__cap { inset: 12px; border: 1px solid var(--og-border); background: #1a1f26; }
.og-ring__label { color: var(--og-muted); font: 500 10px var(--og-mono); text-transform: uppercase; }
.og-ring__label--active { color: var(--og-accent); }
@keyframes og-ring-breath { 0%, 100% { opacity: 1; } 50% { opacity: 0.2; } }
@keyframes og-ring-hue { to { filter: hue-rotate(360deg); } }
@keyframes og-ring-spin { to { transform: rotate(360deg); } }

.og-swatches { display: grid; grid-auto-columns: minmax(0, 1fr); grid-auto-flow: column; gap: 4px; }
.og-swatch { height: 28px; border-radius: 2px; }
.og-swatch--selected { box-shadow: 0 0 0 1px var(--og-surface), 0 0 0 3px var(--og-accent); }
.og-swatch.og-focused { box-shadow: 0 0 0 1px var(--og-surface), 0 0 0 3px var(--og-text); }

.og-slider { display: flex; align-items: center; gap: 8px; }
.og-slider-ends { display: flex; justify-content: space-between; margin: -4px 44px 0; color: var(--og-muted); font: 500 9px var(--og-mono); text-transform: uppercase; }
.og-slider__caption { width: 40px; flex-shrink: 0; color: var(--og-muted); font: 500 10px var(--og-mono); text-transform: uppercase; }
.og-slider__track {
  position: relative;
  flex-grow: 1;
  height: 12px;
  border: 1px solid var(--og-border);
  border-radius: 2px;
}
.og-slider__track.og-focused { border-color: var(--og-accent); box-shadow: 0 0 0 2px var(--og-surface), 0 0 0 3px var(--og-accent); }
.og-slider__notch { position: absolute; top: -4px; width: 2px; height: 18px; margin-left: -1px; background: var(--og-dim); }
.og-slider__thumb {
  position: absolute;
  top: -5px;
  width: 12px;
  height: 20px;
  box-shadow: 0 0 0 2px var(--og-surface);
}
.og-slider__ends {
  display: flex;
  justify-content: space-between;
  margin-top: -2px;
  padding: 0 48px;
  color: var(--og-muted);
  font: 500 9px var(--og-mono);
  text-transform: uppercase;
}
.og-slider__ends--captioned { padding-left: 96px; }
.og-slider__end--on { color: var(--og-accent); font-weight: 700; }
.og-choices__note { margin-top: -4px; color: var(--og-muted); font: 500 10px/1.35 var(--og-mono); text-align: center; text-transform: uppercase; }

/* Fans: two cards side by side for the fans and for the temperatures, then the curve. */
.og-pair { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
.og-fan { display: flex; flex-direction: column; align-items: center; gap: 4px; padding: 10px; border: 1px solid var(--og-border); border-radius: 2px; background: var(--og-surface); }
.og-fan__gauge { position: relative; width: 104px; height: 78px; }
.og-fan__tick { position: absolute; top: 50px; left: 50%; width: 3px; height: 8px; margin: -6px 0 0 -1.5px; background: #262d36; }
.og-fan__tick--major { height: 12px; }
.og-fan__tick--on { background: var(--og-accent); }
.og-fan__reading { position: absolute; top: 36px; right: 0; left: 0; display: flex; flex-direction: column; align-items: center; gap: 1px; }
.og-fan__rpm { font: 700 17px/1 var(--og-mono); white-space: nowrap; }
.og-fan__unit { color: var(--og-muted); font: 500 9px var(--og-mono); text-transform: uppercase; }
.og-fan__name { font-size: 11px; font-weight: 700; letter-spacing: 0.06em; text-transform: uppercase; white-space: nowrap; }
.og-fan__part { margin-top: -2px; color: var(--og-muted); font: 500 10px var(--og-mono); text-transform: uppercase; white-space: nowrap; }
.og-fan__spark { width: 108px; height: 30px; margin-top: 4px; }
.og-fan__base { stroke: var(--og-divider); stroke-width: 1; }
.og-fan__line { fill: none; stroke: var(--og-accent); stroke-width: 1.6; stroke-linejoin: round; }
.og-fan__ends { display: flex; justify-content: space-between; width: 108px; color: var(--og-dim); font: 500 9px var(--og-mono); text-transform: uppercase; white-space: nowrap; }
.og-temp { display: flex; align-items: center; gap: 8px; padding: 8px 10px; border: 1px solid var(--og-border); border-radius: 2px; background: var(--og-surface); color: var(--og-accent); }
.og-temp svg { flex-shrink: 0; }
.og-temp__text { display: flex; flex-direction: column; gap: 1px; min-width: 0; color: var(--og-text); }
.og-temp__value { font: 700 17px/1.1 var(--og-mono); }
.og-temp__name { color: var(--og-muted); font-size: 10px; font-weight: 700; letter-spacing: 0.08em; text-transform: uppercase; white-space: nowrap; }
.og-curve { display: block; width: 100%; height: auto; }
.og-curve__grid { stroke: var(--og-track); stroke-width: 1; }
.og-curve__axis { stroke: var(--og-border); stroke-width: 1; }
.og-curve__scale { fill: var(--og-muted); font: 500 10px var(--og-mono); }
.og-curve__now { stroke: var(--og-dim); stroke-width: 1; stroke-dasharray: 3 3; }
.og-curve__line { fill: none; stroke: var(--og-accent); stroke-width: 2; stroke-linejoin: round; }
.og-curve__tail { fill: none; stroke: var(--og-dim); stroke-width: 2; stroke-dasharray: 4 3; }
.og-curve__point { fill: var(--og-accent); stroke: var(--og-surface); stroke-width: 2; transition: y 0.2s ease; }
.og-curve__point--picked { stroke: var(--og-text); }
.og-curve__dot { fill: var(--og-surface); stroke: var(--og-text); stroke-width: 2; }
.og-curve__target { stroke: var(--og-accent); stroke-width: 1; stroke-dasharray: 2 3; }

/* The Power screen's dial: a tick a watt from 7 to 35 W on a 240° arc, every fifth one longer. */
.og-dial {
  display: flex;
  justify-content: center;
  padding: 10px 12px;
  border: 1px solid var(--og-border);
  border-radius: 2px;
  background: var(--og-surface);
}
.og-dial__face { position: relative; width: 140px; height: 124px; }
.og-dial__tick { position: absolute; top: 70px; left: 50%; width: 3px; height: 9px; margin: -7px 0 0 -1.5px; background: #262d36; }
.og-dial__tick--major { height: 13px; }
.og-dial__tick--on { background: var(--og-accent); }
.og-dial__tick--drawn { background: var(--og-dim); }
.og-dial__tick--locked { background: transparent; box-shadow: inset 0 0 0 1px #3a434e; }
.og-dial__lock { position: absolute; right: 15px; bottom: 4px; display: flex; color: var(--og-dim); }
.og-dial__center { position: absolute; top: 44px; right: 0; left: 0; display: flex; flex-direction: column; align-items: center; gap: 2px; }
.og-dial__reading { display: flex; align-items: baseline; gap: 4px; }
.og-dial__value { font: 700 36px/1 var(--og-mono); }
.og-dial__unit { color: var(--og-muted); font: 500 12px var(--og-mono); text-transform: uppercase; }
.og-dial__label { color: var(--og-muted); font: 500 9px var(--og-mono); text-transform: uppercase; white-space: nowrap; }
.og-dial__end { position: absolute; bottom: 4px; color: var(--og-muted); font: 500 9px var(--og-mono); }
.og-dial__end--low { left: 4px; }
.og-dial__end--high { right: 0; }
.og-dial__readout {
  display: flex;
  flex-direction: column;
  gap: 4px;
  color: var(--og-muted);
  font: 500 10px/1.35 var(--og-mono);
  text-transform: uppercase;
}
.og-dial__readout b { color: var(--og-text); }
.og-dial__status { display: flex; align-items: flex-start; gap: 5px; }
.og-dial__status::before { content: ""; flex-shrink: 0; width: 7px; height: 7px; margin-top: 3px; background: var(--og-dim); }
.og-dial__status--problem { color: var(--og-danger-text); }
.og-dial__status--problem::before { background: var(--og-danger); }

/* The TDP card: the dial on the left, the title and the power drawn beside it. They start a little
   over the middle and stay there as the status line comes and goes. */
.og-tdp { display: flex; align-items: flex-start; gap: 6px; }
.og-tdp .og-dial__face { flex-shrink: 0; margin-left: -8px; }
.og-tdp__side { display: flex; flex-direction: column; gap: 10px; min-width: 0; padding-top: 10px; }

.og-limits { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 5px; }
/* The longest notes, 16 and 24 characters, each fit on one line: the card keeps its height as they change. */
.og-limits--two { grid-template-columns: 99px minmax(0, 1fr); }
.og-limits--two .og-limit { padding: 6px 5px; }
.og-limit { display: flex; flex-direction: column; gap: 2px; padding: 6px 7px; border: 1px solid var(--og-track); background: var(--og-panel); }
.og-limit__value { font: 700 13px var(--og-mono); text-transform: uppercase; white-space: nowrap; }
.og-limit__value--boost { color: var(--og-accent); }
.og-limit__code { font: 500 9px var(--og-mono); }
.og-limit__label { color: var(--og-muted); font: 500 9px var(--og-mono); text-transform: uppercase; }

.og-battery {
  display: flex;
  flex-direction: column;
  gap: 5px;
  padding: 8px 2px 0;
  border-top: 1px solid var(--og-divider);
  color: var(--og-muted);
  font: 500 10px var(--og-mono);
  text-transform: uppercase;
}
.og-battery__row { display: flex; justify-content: space-between; gap: 8px; }
.og-battery b { color: var(--og-text); }

.og-colour-value { display: flex; align-items: center; justify-content: center; gap: 10px; padding-top: 8px; border-top: 1px solid var(--og-border); }
.og-colour-value__swatch { width: 18px; height: 18px; border-radius: 2px; }
.og-colour-value__hex { font: 700 17px var(--og-mono); letter-spacing: 0.04em; }

.og-note { padding: 10px; border: 1px solid var(--og-border); border-radius: 2px; color: var(--og-text-soft); font-size: 11px; line-height: 1.45; }

.og-options { display: flex; flex-direction: column; gap: 5px; }
.og-option { display: flex; align-items: center; gap: 10px; padding: 7px 10px; border: 1px solid var(--og-border); border-radius: 2px; background: var(--og-surface); }
.og-option.og-focused { border-color: var(--og-accent); }
.og-option--selected { border-color: var(--og-accent); background: rgba(255, 176, 32, 0.06); }
.og-option--selected.og-focused { box-shadow: 0 0 0 2px var(--og-panel), 0 0 0 4px var(--og-accent); }
/* The picked option and what it opens are one frame; the ring stays inside, clear of the seam. */
.og-option--open { border-bottom: 0; border-radius: 2px 2px 0 0; }
.og-option--open.og-focused { box-shadow: inset 0 0 0 2px var(--og-accent); }
.og-option__below { display: flex; flex-direction: column; gap: 10px; margin-top: -5px; padding: 2px 10px 9px; border: 1px solid var(--og-accent); border-top: 0; border-radius: 0 0 2px 2px; background: rgba(255, 176, 32, 0.06); }
.og-option__below .og-choice { font-size: 11px; letter-spacing: 0.06em; }
.og-option__mark { display: flex; align-items: center; justify-content: center; width: 14px; height: 14px; flex-shrink: 0; box-sizing: border-box; border: 1px solid var(--og-dim); }
.og-option--selected .og-option__mark { border-color: var(--og-accent); }
.og-option--selected .og-option__mark::after { content: ""; width: 6px; height: 6px; background: var(--og-accent); }
.og-option__text { display: flex; flex-direction: column; gap: 3px; min-width: 0; }
.og-option__name { font-size: 11px; font-weight: 700; letter-spacing: 0.06em; text-transform: uppercase; }
.og-option--selected .og-option__name { color: var(--og-accent); }
.og-option__detail { color: var(--og-muted); font: 500 10px/1.35 var(--og-mono); text-transform: uppercase; }

.og-column { display: flex; flex-direction: column; gap: 6px; }
.og-column__item {
  display: flex;
  align-items: center;
  gap: 8px;
  min-height: 36px;
  padding: 0 6px 0 10px;
  border: 1px solid var(--og-border);
  border-radius: 2px;
  background: var(--og-surface);
  color: var(--og-muted);
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.06em;
  text-transform: uppercase;
}
.og-column__item--own { border-color: var(--og-accent); background: rgba(255, 176, 32, 0.06); color: var(--og-accent); }
.og-column__number { width: 14px; color: var(--og-dim); font: 500 10px var(--og-mono); }
.og-column__name { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.og-column__item .og-icon-button { width: 30px; height: 28px; }

.og-actions { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 6px; }
.og-button {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 36px;
  border: 1px solid var(--og-border);
  border-radius: 2px;
  background: var(--og-surface);
  color: var(--og-text);
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.08em;
  text-transform: uppercase;
}
.og-button.og-focused { border-color: var(--og-accent); color: var(--og-accent); }
.og-button.og-button--primary { border-color: var(--og-accent); background: var(--og-accent); color: #14100a; }
.og-button.og-button--primary.og-focused { color: #14100a; box-shadow: 0 0 0 2px var(--og-panel), 0 0 0 4px var(--og-accent); }
.og-button--wide { grid-column: 1 / -1; }

/* "Restore everything": the button, and the question that opens in its place. */
.og-restore { display: flex; flex-direction: column; gap: 10px; margin-top: 4px; }
.og-restore--asking { padding: 12px; border: 1px solid var(--og-border); border-radius: 2px; background: var(--og-surface); }
.og-restore__title { font-size: 14px; font-weight: 700; letter-spacing: 0.08em; text-transform: uppercase; }
.og-restore__text { color: var(--og-text-soft); font-size: 11px; line-height: 1.45; }
.og-restore__note { color: var(--og-muted); font-size: 11px; line-height: 1.45; }
.og-restore__danger { color: var(--og-danger-text); font-size: 11px; line-height: 1.45; }

.og-disabled { opacity: 0.4; }

.og-hint { margin-top: -4px; color: var(--og-muted); font-size: 11px; line-height: 1.45; }

.og-facts {
  display: grid;
  grid-template-columns: 90px minmax(0, 1fr);
  gap: 6px 8px;
  margin: 0;
  padding: 10px;
  border: 1px solid var(--og-border);
  border-radius: 2px;
  background: var(--og-surface);
  font: 500 10px var(--og-mono);
  text-transform: uppercase;
}
.og-facts__row { display: contents; }
.og-facts dt { color: var(--og-muted); }
.og-facts dd { margin: 0; overflow-wrap: anywhere; }

.og-list {
  display: flex;
  flex-direction: column;
  border: 1px solid var(--og-border);
  border-radius: 2px;
  background: var(--og-surface);
}
.og-list__item {
  padding: 8px 10px;
  border-bottom: 1px solid var(--og-track);
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.06em;
  text-transform: uppercase;
}
.og-list__item:last-child { border-bottom: 0; }

.og-notice {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px;
  border: 1px solid var(--og-border);
  border-radius: 2px;
  background: var(--og-surface);
  color: var(--og-muted);
  font: 500 10px var(--og-mono);
  text-transform: uppercase;
}

/* What is in place already, a line with a check mark for each thing. */
.og-checks {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 10px;
  border: 1px solid var(--og-border);
  border-radius: 2px;
  color: var(--og-muted);
  font: 500 10px/1.35 var(--og-mono);
  text-transform: uppercase;
}
.og-checks__line { display: flex; align-items: center; gap: 8px; }
.og-checks__line svg { flex-shrink: 0; color: var(--og-accent); }

/* How far a download has come. */
.og-progress { position: relative; height: 8px; background: var(--og-track); }
.og-progress__done { position: absolute; top: 0; bottom: 0; left: 0; background: var(--og-accent); }

/* A line across the screen, before a part that is of another kind than the rows above it. */
.og-divider { height: 1px; margin-top: 6px; background: var(--og-divider); }
/* A sentence with a switch, without a frame: a check, not one more row of the list above. */
.og-plain-switch { display: flex; align-items: center; gap: 10px; }
.og-plain-switch__text { flex: 1; min-width: 0; color: var(--og-text-soft); font-size: 11px; line-height: 1.45; }
.og-plain-switch .og-switch { position: relative; top: auto; right: auto; flex-shrink: 0; margin-top: 0; }
.og-plain-switch.og-focused .og-switch { box-shadow: 0 0 0 2px var(--og-panel), 0 0 0 4px var(--og-accent); }

.og-alert {
  display: flex;
  gap: 8px;
  padding: 10px;
  border: 1px solid var(--og-danger);
  border-radius: 2px;
  background: var(--og-danger-wash);
}
.og-alert__icon { display: flex; flex-shrink: 0; color: var(--og-danger); }
.og-alert__body { display: flex; flex-direction: column; gap: 4px; min-width: 0; }
.og-alert__title { color: var(--og-danger-text); font-size: 11px; font-weight: 700; letter-spacing: 0.08em; text-transform: uppercase; }
.og-alert__text { color: var(--og-text-soft); font-size: 11px; line-height: 1.45; overflow-wrap: anywhere; }
/* The same block for a state the user chose: grey, not a problem. */
.og-alert__advice { display: block; margin-top: 8px; color: var(--og-text); }
.og-alert--chosen { border-color: var(--og-border); background: var(--og-surface); }
.og-alert--chosen .og-alert__icon { color: var(--og-muted); }
.og-alert--chosen .og-alert__title { color: var(--og-text); }

/* The monitoring as a game shows it, at half its size: the panel's pixels are two of the screen's. */
.og-monitor { overflow: hidden; border: 1px solid var(--og-border); border-radius: 2px; background: linear-gradient(100deg, #23313b 0%, #3f6d6a 34%, #d8b878 62%, #f1e3c0 78%, #7d4a35 100%); }
.og-monitor--top { padding-bottom: 26px; }
.og-monitor--bottom { padding-top: 26px; }
.og-monitor__line {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 3px 5px;
  min-height: 25px;
  padding: 6px 7px;
  font-family: var(--og-mono);
  font-weight: 700;
  line-height: 1.25;
  text-shadow: -1px 0 #000, 1px 0 #000, 0 -1px #000, 0 1px #000;
}
.og-monitor__part { display: inline-flex; align-items: center; gap: 5px; white-space: nowrap; }
.og-monitor__value { display: inline-flex; align-items: flex-start; }
.og-monitor__small { font-size: 0.7em; }
.og-monitor__unit { color: #ffffff; font-size: 0.55em; line-height: 1.3; }
.og-monitor__rule { width: 1px; height: 0.9em; background: #ad64c1; box-shadow: 0 0 0 1px rgba(0, 0, 0, 0.6); }
.og-monitor__share { display: flex; gap: 1px; height: 6px; overflow: hidden; background: var(--og-track); }
.og-monitor__share span { flex-shrink: 0; }
.og-monitor__note { color: var(--og-muted); font: 500 10px/1.35 var(--og-mono); text-transform: uppercase; }
.og-monitor__note--over { color: var(--og-accent); }
.og-monitor-box { display: flex; flex-direction: column; gap: 5px; }
/* Over the list it is chosen from, in the panel's own colour: the rows go under it, and under the
   shadow that fills the space up to the title row. */
.og-monitor-pinned { position: sticky; z-index: 1; padding-bottom: 8px; background: #0e141b; box-shadow: 0 -10px 0 #0e141b; }

/* The blocks of the monitoring: a row to switch and to move, and under it the values it adds. */
.og-blocks { display: flex; flex-direction: column; gap: 6px; }
.og-block { display: flex; flex-direction: column; gap: 8px; padding: 9px 10px; border: 1px solid var(--og-border); border-radius: 2px; background: var(--og-surface); }
.og-block:has(.og-focused) { border-color: var(--og-accent); }
.og-block--lifted { border-color: var(--og-accent); background: rgba(255, 176, 32, 0.08); }
.og-block__head { display: flex; align-items: center; gap: 9px; min-height: 28px; }
.og-block__grip { display: flex; flex-shrink: 0; padding: 4px 2px; color: var(--og-dim); }
.og-block--lifted .og-block__grip { color: var(--og-accent); }
.og-block__titles { display: flex; flex-direction: column; flex-grow: 1; gap: 3px; min-width: 0; }
.og-block__name { color: var(--og-dim); font-size: 11px; font-weight: 700; letter-spacing: 0.06em; text-transform: uppercase; }
.og-block__about { color: var(--og-muted); font: 500 10px/1.35 var(--og-mono); text-transform: uppercase; }
.og-block .og-check__box { position: static; flex-shrink: 0; margin-top: 0; }
.og-block__head.og-focused .og-check__box { box-shadow: 0 0 0 2px var(--og-surface), 0 0 0 4px var(--og-accent); }
.og-block__arrows { display: flex; flex-shrink: 0; gap: 4px; }
.og-block__arrows .og-icon-button { width: 30px; height: 28px; background: var(--og-panel); color: var(--og-accent); }
.og-block__extras { display: flex; gap: 6px; padding-left: 23px; }
.og-extra {
  display: flex;
  flex: 1 1 auto;
  align-items: center;
  justify-content: center;
  gap: 5px;
  height: 26px;
  padding: 0 4px;
  border: 1px solid var(--og-border);
  border-radius: 2px;
  background: var(--og-panel);
  color: var(--og-muted);
  font-size: 9px;
  font-weight: 700;
  letter-spacing: 0.02em;
  text-transform: uppercase;
  white-space: nowrap;
}
.og-extra::before { content: ""; width: 7px; height: 7px; border: 1px solid currentColor; }
.og-extra--on { border-color: var(--og-accent); background: rgba(255, 176, 32, 0.08); color: var(--og-accent); }
.og-extra--on::before { background: currentColor; }
.og-extra.og-focused { box-shadow: 0 0 0 1px var(--og-surface), 0 0 0 3px var(--og-accent); }

.og-about { margin-top: 2px; padding-top: 6px; border-top: 1px solid var(--og-divider); }
.og-about__card {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 4px 6px;
  border: 1px solid transparent;
  border-radius: 2px;
  color: var(--og-accent);
}
.og-about__card.og-focused { border-color: var(--og-accent); }
.og-about__lines {
  display: flex;
  flex-direction: column;
  gap: 3px;
  color: var(--og-muted);
  font: 500 10px var(--og-mono);
  text-transform: uppercase;
}
.og-about__name { color: var(--og-text); }
.og-about__name b { letter-spacing: 0.16em; }
`;
