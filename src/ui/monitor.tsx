// SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
// SPDX-License-Identifier: GPL-3.0-or-later

import { useRef } from "react";

import type { Monitoring } from "../backend";
import { useMessages } from "../i18n";
import { lineOf, type Column, type Part } from "../monitoring";
import { usePinned } from "./scrollTop";

/** MangoHud's font at 24 px, in the panel's pixels: half of the screen's. */
const FONT_PX = 10.18;

interface MonitorProps {
  monitoring: Monitoring;
}

/**
 * The monitoring over a piece of a game, with the text and the background at the size and the
 * darkness picked. A game has it in one line, which the panel is too narrow for: here it wraps, and
 * the bar under it shows how much of the screen's width the line takes.
 */
export function Monitor({ monitoring }: MonitorProps) {
  const t = useMessages();
  const { blocks, size, background, place } = monitoring;
  const line = lineOf(blocks, size);
  const percent = Math.round(line.width);
  const over = percent > 100;
  const empty = line.parts.length === 0;
  const note = empty ? t.monitoring.nothing : over ? t.monitoring.tooWide(percent) : t.monitoring.width(percent);
  return (
    <div className="og-monitor-box">
      <div className={`og-monitor og-monitor--${place}`} role="img" aria-label={t.monitoring.picture}>
        <div
          className="og-monitor__line"
          style={{ background: `rgba(2, 2, 2, ${background / 100})`, fontSize: `${(FONT_PX * size) / 24}px` }}
        >
          {line.parts.map((part, index) => (
            <PartOfLine key={`${part.block}-${index}`} part={part} last={index === line.parts.length - 1} />
          ))}
        </div>
      </div>
      <div className="og-monitor__share" aria-hidden="true">
        {line.parts.map((part, index) => (
          <span
            key={`${part.block}-${index}`}
            style={{ width: `${part.width}%`, background: part.columns[0]?.colour }}
          />
        ))}
      </div>
      <span className={over || empty ? "og-monitor__note og-monitor__note--over" : "og-monitor__note"}>{note}</span>
    </div>
  );
}

/** The monitoring kept in view over the list its blocks are chosen from. */
export function PinnedMonitor({ monitoring }: MonitorProps) {
  const box = useRef<HTMLDivElement>(null);
  usePinned(box);
  return (
    <div className="og-monitor-pinned" ref={box}>
      <Monitor monitoring={monitoring} />
    </div>
  );
}

function PartOfLine({ part, last }: { part: Part; last: boolean }) {
  return (
    <span className="og-monitor__part">
      {part.columns
        .filter((column) => column.kind !== "empty")
        .map((column, index) => (column.kind === "graph" ? <Graph key={index} /> : <Value key={index} column={column} />))}
      {!last && <span className="og-monitor__rule" />}
    </span>
  );
}

function Value({ column }: { column: Column }) {
  const { text, unit, colour, small, smallUnit } = column;
  return (
    <span className={small ? "og-monitor__value og-monitor__small" : "og-monitor__value"} style={{ color: colour }}>
      {text}
      {smallUnit ? <span className="og-monitor__unit">{unit}</span> : unit}
    </span>
  );
}

function Graph() {
  return (
    <svg width="66" height="12" viewBox="0 0 66 12" aria-hidden="true">
      <polyline
        points="0,8 6,8 9,6 12,8 22,8 25,4 28,8 40,7 46,8 50,3 53,8 66,8"
        fill="none"
        stroke="#00ff00"
        strokeWidth="1"
      />
    </svg>
  );
}
