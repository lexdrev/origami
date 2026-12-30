// SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
// SPDX-License-Identifier: GPL-3.0-or-later

import { describe, expect, it } from "vitest";

import type { BlockChoice, Monitoring } from "./backend";
import {
  allBlocks,
  FIRST_MONITORING,
  hasOwnSet,
  lineOf,
  moved,
  setOf,
  shownBlocks,
  withExtra,
  withOwnBlocks,
  withSet,
  withShown,
} from "./monitoring";

const main = FIRST_MONITORING.blocks;
const names = (blocks: readonly BlockChoice[]) => blocks.map(({ block }) => block);
const full = withSet(FIRST_MONITORING, "full");

describe("sets of the monitoring", () => {
  it("are known by what they show, not by what they leave out", () => {
    expect(setOf(main)).toBe("main");
    expect(setOf(allBlocks(main))).toBe("main");
    expect(setOf(full.blocks)).toBe("full");
    expect(setOf(moved(main, 0, 1))).toBe("own");
    expect(setOf(withExtra(main, "clock", "seconds", true))).toBe("own");
  });

  it("bring the text to a size their line fits the screen at", () => {
    for (const set of ["short", "main", "full"] as const) {
      const { blocks, size } = withSet({ ...FIRST_MONITORING, size: 28 }, set);
      expect(lineOf(blocks, size).width).toBeLessThan(100);
    }
    expect(lineOf(full.blocks, 24).width).toBeGreaterThan(100);
  });

  it("keep the user's own blocks for later", () => {
    const own = withOwnBlocks(FIRST_MONITORING, withShown(main, "fsr", false));

    const short = withSet(own, "short");

    expect(setOf(short.blocks)).toBe("short");
    expect(withSet(short, "own").blocks).toEqual(own.blocks);
  });

  it("keep the size of the text with them", () => {
    const own: Monitoring = { ...withOwnBlocks(FIRST_MONITORING, withShown(main, "fsr", false)), size: 28 };

    const away = withSet(withSet(own, "full"), "short");

    expect(away.size).toBe(withSet(FIRST_MONITORING, "short").size);
    expect(withSet(away, "own").size).toBe(28);
  });

  it("are the user's own only while no ready one is the same", () => {
    expect(hasOwnSet(FIRST_MONITORING)).toBe(false);
    expect(hasOwnSet(withOwnBlocks(FIRST_MONITORING, withShown(main, "fsr", false)))).toBe(true);
    expect(hasOwnSet(withOwnBlocks(FIRST_MONITORING, [...main]))).toBe(false);
  });
});

describe("blocks of the monitoring", () => {
  it("are all there to choose from, the chosen ones first", () => {
    const blocks = allBlocks([{ block: "clock", shown: true, extras: [] }]);

    expect(names(blocks)).toEqual(["clock", "fps", "gpu", "cpu", "ram", "vram", "battery", "fsr", "refresh", "hdr"]);
    expect(names(shownBlocks(blocks))).toEqual(["clock"]);
    // Switched on, a block comes with what the main set has of it.
    expect(blocks[1]?.extras).toEqual(["average", "low", "graph"]);
  });

  it("keep their place and their values while they are not shown", () => {
    const off = withShown(main, "gpu", false);

    expect(names(off)).toEqual(names(main));
    expect(withShown(off, "gpu", true)).toEqual(main);
  });

  it("have their values in the order they are drawn, whichever was picked first", () => {
    const colder = withExtra(withExtra(main, "gpu", "temperature", false), "gpu", "clock", true);

    expect(colder[1]?.extras).toEqual(["power", "clock"]);
    expect(withExtra(colder, "gpu", "temperature", true)[1]?.extras).toEqual(["temperature", "power", "clock"]);
  });

  it("move by one place and stop at the ends", () => {
    expect(names(moved(main, 1, -1)).slice(0, 2)).toEqual(["gpu", "fps"]);
    expect(names(moved(main, 0, 1)).slice(0, 2)).toEqual(["gpu", "fps"]);
    expect(moved(main, 0, -1)).toEqual(main);
    expect(moved(main, main.length - 1, 1)).toEqual(main);
  });
});

describe("the line in a game", () => {
  it("takes the share of the screen a photo of the console shows", () => {
    // The user's own file on 2026-12-30: 24 px, with seconds and the word TIME. FPS stood there as
    // GAMESCOPE, and after every number once more, so ORIGAMI's line is shorter by those.
    const clock = withExtra(withExtra(main, "clock", "seconds", true), "clock", "label", true);

    expect(lineOf(clock, 24).width).toBeGreaterThan(lineOf(main, 24).width);
    expect(lineOf(clock, 24).width).toBeLessThan(100);
  });

  it("draws the averages and the graph apart from the frame rate", () => {
    const parts = (extras: BlockChoice["extras"]) => lineOf([{ block: "fps", shown: true, extras }], 24).parts.length;

    expect(parts([])).toBe(1);
    expect(parts(["average"])).toBe(2);
    expect(parts(["average", "low"])).toBe(2);
    expect(parts(["average", "low", "graph"])).toBe(3);
  });

  it("grows with the text, but for the graph", () => {
    const width = (blocks: BlockChoice[], size: Monitoring["size"]) => lineOf(blocks, size).width;

    expect(width(main, 28)).toBeGreaterThan(width(main, 24));
    expect(width(main, 28) / width(main, 20)).toBeLessThan(28 / 20);
  });

  it("is empty with nothing shown", () => {
    expect(lineOf(withShown([{ block: "fps", shown: true, extras: [] }], "fps", false), 24)).toEqual({
      parts: [],
      width: 0,
    });
  });
});
