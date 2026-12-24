// SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
// SPDX-License-Identifier: GPL-3.0-or-later

import { describe, expect, it } from "vitest";

import type { VideoMemory } from "./backend";
import { fittedGb, memoryView } from "./vram";

// 10 GB for the graphics, as read on the console.
const console10: VideoMemory = { nowMb: 10_240, usedMb: 826, systemMb: 13_565, auto: false, topGb: 16, writtenGb: null };

describe("memoryView", () => {
  it("shows the size this start has", () => {
    expect(memoryView(console10, null)).toEqual({
      position: 10,
      shownMb: 10_240,
      auto: false,
      changed: false,
      waiting: false,
      borrowedMb: 0,
      systemNowMb: 13_565,
      systemMb: 13_565,
      tight: false,
    });
  });

  it("counts what a picked size leaves the system", () => {
    expect(memoryView(console10, 8)).toMatchObject({ position: 8, changed: true, waiting: false, systemMb: 15_613 });
  });

  it("is unchanged once the size it had is picked again", () => {
    expect(memoryView(console10, 10).changed).toBe(false);
  });

  it("waits for a restart with a written size, until the old one is written back", () => {
    const written = { ...console10, writtenGb: 8 };
    expect(memoryView(written, null)).toMatchObject({ position: 8, changed: false, waiting: true });
    expect(memoryView(written, 10)).toMatchObject({ changed: true, waiting: false, systemMb: 13_565 });
    expect(memoryView({ ...console10, writtenGb: 10 }, null)).toMatchObject({ changed: false, waiting: false });
  });

  it("does not know what Auto gives before a start with it", () => {
    expect(memoryView(console10, 0)).toMatchObject({ position: 0, shownMb: null, auto: true, systemMb: null });
    expect(memoryView({ ...console10, auto: true }, null)).toMatchObject({
      position: 0,
      shownMb: 10_240,
      changed: false,
      systemMb: 13_565,
    });
  });

  it("takes what the graphics borrow from the system", () => {
    // A game on the console with Auto: 0.5 + 3.0 GB in use, 19.6 GB left.
    const game: VideoMemory = { nowMb: 512, usedMb: 3612, systemMb: 23_117, auto: true, topGb: 16, writtenGb: null };
    expect(memoryView(game, null)).toMatchObject({ borrowedMb: 3072, systemNowMb: 20_045, systemMb: 20_045 });
    expect(memoryView(game, 8)).toMatchObject({ systemNowMb: 20_045, systemMb: 15_437 });
    expect(memoryView({ ...console10, usedMb: 3612 }, null)).toMatchObject({ borrowedMb: 0, systemMb: 13_565 });
  });

  it("ends the scale at 8 GB on a console with 16 GB", () => {
    const ally: VideoMemory = { nowMb: 4096, usedMb: 900, systemMb: 11_600, auto: false, topGb: 8, writtenGb: null };
    expect(memoryView(ally, 6)).toMatchObject({ position: 6, systemMb: 9552, tight: false });
    expect(memoryView(ally, 8)).toMatchObject({ position: 8, systemMb: 7504, tight: true });
    expect(fittedGb(ally)).toBe(16);
  });

  it("tells Auto from the same size chosen by hand", () => {
    expect(memoryView({ ...console10, auto: true }, 10).changed).toBe(true);
  });

  it("keeps the slider on the scale for a size of the BIOS that is not on it", () => {
    const half = { ...console10, nowMb: 512, systemMb: 23_293 };
    expect(memoryView(half, null)).toMatchObject({ position: 1, shownMb: 512, changed: false });
    expect(memoryView(half, 1).changed).toBe(true);
  });

  it.each([
    [12, false],
    [13, true],
    [16, true],
  ])("warns of little memory from 13 GB on: %i", (picked, tight) => {
    expect(memoryView(console10, picked).tight).toBe(tight);
  });
});

it("tells the memory the console is sold with", () => {
  expect(fittedGb(console10)).toBe(24);
});
