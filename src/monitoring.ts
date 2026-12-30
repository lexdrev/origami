// SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
// SPDX-License-Identifier: GPL-3.0-or-later

import type { BlockChoice, Monitoring, MonitoringBlock, MonitoringExtra } from "./backend";

// The monitoring in the games (origami.monitoring): the ready sets, the user's own list of blocks,
// and how MangoHud draws them, for the picture on the screen.

/** The values a block may add to its main one, in the order they are drawn. */
export const EXTRAS: Record<MonitoringBlock, readonly MonitoringExtra[]> = {
  fps: ["average", "low", "graph"],
  gpu: ["temperature", "power", "clock"],
  cpu: ["temperature", "power", "clock"],
  ram: [],
  vram: [],
  battery: ["time", "power"],
  fsr: [],
  clock: ["seconds", "label"],
  refresh: [],
  hdr: [],
};
/** The blocks in the order ORIGAMI offers them. */
const ORDER = Object.keys(EXTRAS) as MonitoringBlock[];

export const SIZES = [20, 24, 28] as const;
export const BACKGROUNDS = [0, 15, 30, 50] as const;

const shown = (block: MonitoringBlock, ...extras: MonitoringExtra[]): BlockChoice => ({ block, shown: true, extras });

/** The ready sets, each with the size of the text its line fits the screen at. */
const READY = {
  short: {
    size: 24,
    blocks: [shown("fps"), shown("gpu", "temperature"), shown("cpu", "temperature"), shown("battery", "time")],
  },
  main: {
    size: 24,
    blocks: [
      shown("fps", "average", "low", "graph"),
      shown("gpu", "temperature", "power"),
      shown("cpu", "temperature", "power"),
      shown("ram"),
      shown("vram"),
      shown("battery", "time"),
      shown("fsr"),
      shown("clock"),
    ],
  },
  full: {
    size: 20,
    blocks: [
      shown("fps", "average", "low", "graph"),
      shown("gpu", "temperature", "power", "clock"),
      shown("cpu", "temperature", "power", "clock"),
      shown("ram"),
      shown("vram"),
      shown("battery", "time", "power"),
      shown("fsr"),
      shown("clock"),
    ],
  },
} as const satisfies Record<string, Pick<Monitoring, "size"> & { blocks: readonly BlockChoice[] }>;

export type MonitoringSet = keyof typeof READY | "own";
export const MONITORING_SETS: readonly MonitoringSet[] = ["short", "main", "full", "own"];

/** What the monitoring shows when it is first switched on. */
export const FIRST_MONITORING: Monitoring = {
  enabled: true,
  blocks: [...READY.main.blocks],
  own: null,
  ownSize: null,
  size: READY.main.size,
  background: 15,
  place: "top",
};

export function shownBlocks(blocks: readonly BlockChoice[]): BlockChoice[] {
  return blocks.filter((choice) => choice.shown);
}

/** The ready set these blocks make, the user's own when none. */
export function setOf(blocks: readonly BlockChoice[]): MonitoringSet {
  const text = (choices: readonly BlockChoice[]) => JSON.stringify(shownBlocks(choices).map((c) => [c.block, c.extras]));
  const same = (set: MonitoringSet) => set !== "own" && text(READY[set].blocks) === text(blocks);
  return MONITORING_SETS.find(same) ?? "own";
}

/** The monitoring with a set picked; the user's own blocks are kept for later under a ready one. */
export function withSet(monitoring: Monitoring, set: MonitoringSet): Monitoring {
  if (set === "own") {
    return { ...monitoring, blocks: monitoring.own ?? monitoring.blocks, size: monitoring.ownSize ?? monitoring.size };
  }
  const ownSize = setOf(monitoring.blocks) === "own" ? monitoring.size : monitoring.ownSize;
  return { ...monitoring, blocks: [...READY[set].blocks], size: READY[set].size, ownSize };
}

/** Whether the user has blocks of their own to show: the ones put together like a ready set are that set. */
export function hasOwnSet(monitoring: Monitoring): boolean {
  return monitoring.own !== null && setOf(monitoring.own) === "own";
}

/** The monitoring with these blocks as the user's own. */
export function withOwnBlocks(monitoring: Monitoring, blocks: BlockChoice[]): Monitoring {
  return { ...monitoring, blocks, own: blocks };
}

/** Every block to choose from: the ones chosen, in their order, and after them the others, not shown. */
export function allBlocks(blocks: readonly BlockChoice[]): BlockChoice[] {
  const others = ORDER.filter((block) => !blocks.some((choice) => choice.block === block));
  const first = (block: MonitoringBlock) => READY.main.blocks.find((choice) => choice.block === block)?.extras ?? [];
  return [...blocks, ...others.map((block) => ({ block, shown: false, extras: [...first(block)] }))];
}

export function withShown(blocks: readonly BlockChoice[], block: MonitoringBlock, on: boolean): BlockChoice[] {
  return blocks.map((choice) => (choice.block === block ? { ...choice, shown: on } : choice));
}

export function withExtra(
  blocks: readonly BlockChoice[],
  block: MonitoringBlock,
  extra: MonitoringExtra,
  on: boolean,
): BlockChoice[] {
  const extras = (choice: BlockChoice) =>
    EXTRAS[block].filter((known) => (known === extra ? on : choice.extras.includes(known)));
  return blocks.map((choice) => (choice.block === block ? { ...choice, extras: extras(choice) } : choice));
}

/** The blocks with the one at `from` moved by `step`; the same ones at the list's end. */
export function moved(blocks: readonly BlockChoice[], from: number, step: -1 | 1): BlockChoice[] {
  const next = [...blocks];
  const [picked] = next.slice(from, from + 1);
  const to = from + step;
  if (picked === undefined || to < 0 || to >= next.length) return next;
  next.splice(from, 1);
  next.splice(to, 0, picked);
  return next;
}

// How MangoHud 0.8.4 draws it (hud_elements.cpp): a table whose columns are as wide as they need,
// 8 px apart, with 16 px more and a line after each element. The line starts 8 px from the screen's
// edge, which the space after its last column stands for here. A value takes four characters, each
// rounded up to a pixel, and stands at their right; the small font is 0.55 of the text.

const SCREEN_WIDTH = 1920;
const AFTER_COLUMN = 8;
const AFTER_ELEMENT = 16;
const GRAPH_WIDTH = 150;
const VALUE_CHARACTERS = 4;
const SMALL = 0.55;
/** A character of MangoHud's font against the size of the text it is asked for. */
const CHARACTER = 0.611 / 1.2;

/** MangoHud's own colours. */
const COLOURS = {
  engine: "#eb5b5b",
  gpu: "#2e9762",
  cpu: "#2e97cb",
  ram: "#c26693",
  vram: "#ad64c1",
  battery: "#ff9078",
  text: "#ffffff",
  good: "#62ff84",
};

export interface Column {
  kind: "label" | "value" | "graph" | "empty";
  text: string;
  unit: string;
  colour: string;
  small: boolean;
  smallUnit: boolean;
}

/** What MangoHud draws between two of its lines: one block of ORIGAMI's is one or more of them. */
export interface Part {
  block: MonitoringBlock;
  columns: Column[];
  /** Its share of the screen's width, in percent. */
  width: number;
}

export interface Line {
  parts: Part[];
  /** The share of the screen's width the line takes, in percent; over 100 it does not fit. */
  width: number;
}

const plain = { unit: "", small: false, smallUnit: false };
const label = (text: string, colour: string, small = false): Column => ({ ...plain, kind: "label", text, colour, small });
const value = (text: string, unit = "", smallUnit = false, colour = COLOURS.text): Column => ({
  ...plain,
  kind: "value",
  text,
  unit,
  colour,
  smallUnit,
});
const EMPTY: Column = { ...plain, kind: "empty", text: "", colour: COLOURS.text };
const GRAPH: Column = { ...plain, kind: "graph", text: "", colour: COLOURS.good };

/** A block with the numbers of a game, as the elements MangoHud draws. */
function columnsOf({ block, extras }: BlockChoice): Column[][] {
  const { engine, text, good } = COLOURS;
  const has = (extra: MonitoringExtra) => extras.includes(extra);
  const when = (extra: MonitoringExtra, ...columns: Column[]) => (has(extra) ? columns : []);
  switch (block) {
    case "fps": {
      const averages = [
        ...when("average", label("AVG", engine), value("83"), EMPTY),
        ...when("low", label("1%", engine), value("34"), EMPTY),
      ];
      const graph = when("graph", GRAPH);
      return [[label("FPS", engine), value("120", "", false, good)], averages, graph].filter((part) => part.length > 0);
    }
    case "gpu":
      return [
        [
          label("GPU", COLOURS.gpu),
          value("50", "%"),
          ...when("temperature", value("45", "°C")),
          ...when("clock", value("1650", "MHz", true)),
          ...when("power", value("6.1", "W", true)),
        ],
      ];
    case "cpu":
      return [
        [
          label("CPU", COLOURS.cpu),
          value("8", "%"),
          ...when("temperature", value("47", "°C")),
          ...when("clock", value("3300", "MHz", true)),
          ...when("power", value("13.3", "W", true)),
        ],
      ];
    case "ram":
      return [[label("RAM", COLOURS.ram), value("5.4", "GiB", true)]];
    case "vram":
      return [[label("VRAM", COLOURS.vram), value("2.1", "GiB", true)]];
    case "battery":
      return [
        [
          label("BATT", COLOURS.battery),
          value("97", "%"),
          ...when("power", value("18.4", "W", true)),
          ...when("time", EMPTY, value("03:42")),
        ],
      ];
    case "fsr":
      return [[label("FSR", engine), value("ON", "", false, good)]];
    case "clock":
      return [
        ...(has("label") ? [[label("TIME", text, true)]] : []),
        [label(has("seconds") ? "15:40:59" : "15:40", text)],
      ];
    case "refresh":
      return [[label("Display Hz", engine, true), { ...value("120"), small: true }]];
    case "hdr":
      return [[label("HDR", engine), value("ON", "", false, good)]];
  }
}

function columnWidth(column: Column, character: number): number {
  const scale = (small: boolean) => (small ? SMALL : 1);
  switch (column.kind) {
    case "graph":
      return GRAPH_WIDTH;
    case "empty":
      return 0;
    case "label":
      return column.text.length * character * scale(column.small);
    case "value": {
      const unit = column.unit === "" ? 0 : 1 + column.unit.length * character * scale(column.smallUnit);
      return VALUE_CHARACTERS * Math.ceil(character) + unit;
    }
  }
}

/** The line MangoHud makes of these blocks with text of this size. */
export function lineOf(blocks: readonly BlockChoice[], size: number): Line {
  const drawn = shownBlocks(blocks).flatMap((choice) =>
    columnsOf(choice).map((columns) => ({ block: choice.block, columns })),
  );
  const parts = drawn.map(({ block, columns }, index) => {
    const own = columns.reduce((sum, column) => sum + columnWidth(column, size * CHARACTER) + AFTER_COLUMN, 0);
    const width = own + (index < drawn.length - 1 ? AFTER_ELEMENT : 0);
    return { block, columns, width: (width / SCREEN_WIDTH) * 100 };
  });
  return { parts, width: parts.reduce((sum, part) => sum + part.width, 0) };
}
