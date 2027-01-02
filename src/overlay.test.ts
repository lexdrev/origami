// SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
// SPDX-License-Identifier: GPL-3.0-or-later

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

// Steam's performance settings store, found in Steam's code only inside Steam. Like Steam's, it is
// made when first asked for, learns its settings when the client reports them, and takes a new
// level only later, when the client reports it back.
const steam = vi.hoisted(() => {
  const requested: number[] = [];
  class PerfStore {
    static instance: PerfStore | null = null;
    static Get() {
      PerfStore.instance ??= new PerfStore();
      return PerfStore.instance;
    }

    msgSettingsGlobal?: { perf_overlay_level: number };

    SetPerfOverlayLevel(level: number) {
      requested.push(level);
    }
  }
  // The Performance tab's hook names the same call and is not the store.
  const useOverlayLevel = () => "SetPerfOverlayLevel";
  // Neither is another store that calls it: asking that one for its instance would be a mistake.
  class OverlaySlider {
    static Get(): never {
      throw new Error("not the performance settings store");
    }

    show(level: number) {
      PerfStore.Get().SetPerfOverlayLevel(level);
    }
  }
  const others = [useOverlayLevel, OverlaySlider, () => undefined];
  const state = { hasStore: true };
  return {
    requested,
    state,
    variables: () => (state.hasStore ? [...others, PerfStore] : others),
    made: () => PerfStore.instance !== null,
    /** The client reports the settings to the store, if Steam has made one. */
    report(level: number) {
      if (PerfStore.instance !== null) PerfStore.instance.msgSettingsGlobal = { perf_overlay_level: level };
    },
    reset() {
      requested.length = 0;
      PerfStore.instance = null;
      state.hasStore = true;
    },
  };
});

// The ES module client: nothing of this is exported, all of it is a variable at the top of a module.
vi.mock("@decky/ui", () => ({
  findModuleExport: () => undefined,
  findVar: (test: (value: unknown) => boolean) => steam.variables().find(test),
}));

const HIDDEN = 0;
const BASIC = 1;
const MEDIUM = 2;
const FULL = 3;
const MINIMAL = 4;

// ORIGAMI keeps the store it found and the level it last set, so every case starts it anew.
const overlay = () => import("./overlay");

/** Steam's localStorage, which the tests run without. */
let kept: Map<string, string>;

beforeEach(() => {
  vi.resetModules();
  steam.reset();
  kept = new Map();
  vi.stubGlobal("localStorage", {
    getItem: (key: string) => kept.get(key) ?? null,
    setItem: (key: string, value: string) => kept.set(key, value),
    removeItem: (key: string) => kept.delete(key),
  });
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("performance overlay", () => {
  it("goes through the levels as Steam's slider shows them, then off", async () => {
    const { nextOverlayLevel } = await overlay();

    expect([HIDDEN, MINIMAL, BASIC, MEDIUM, FULL].map(nextOverlayLevel)).toEqual([MINIMAL, BASIC, MEDIUM, FULL, HIDDEN]);
  });

  it("turns an unknown level off", async () => {
    const { nextOverlayLevel } = await overlay();

    expect(nextOverlayLevel(7)).toBe(HIDDEN);
  });

  it("has Steam make its store ahead of the first press", async () => {
    const { prepareOverlay } = await overlay();

    prepareOverlay();

    expect(steam.made()).toBe(true);
    expect(steam.requested).toEqual([]);
  });

  it("sets the next level, and goes on from it while Steam has not taken it yet", async () => {
    const { cycleOverlay, prepareOverlay } = await overlay();
    prepareOverlay();
    steam.report(FULL);

    expect(cycleOverlay()).toBe(true);
    cycleOverlay();

    expect(steam.requested).toEqual([HIDDEN, MINIMAL]);
  });

  it("goes on from the level Steam reports once Steam has taken it", async () => {
    const { cycleOverlay, prepareOverlay } = await overlay();
    prepareOverlay();
    steam.report(BASIC);
    vi.useFakeTimers();

    cycleOverlay();
    steam.report(MEDIUM);
    vi.advanceTimersByTime(2000);
    cycleOverlay();

    expect(steam.requested).toEqual([MEDIUM, FULL]);
  });

  it("takes the overlay for off while Steam has not told its store the level", async () => {
    const { cycleOverlay } = await overlay();

    cycleOverlay();

    expect(steam.requested).toEqual([MINIMAL]);
  });

  it("tells when this Steam has no such store", async () => {
    steam.state.hasStore = false;
    const { cycleOverlay, prepareOverlay } = await overlay();

    prepareOverlay();

    expect(cycleOverlay()).toBe(false);
    expect(steam.requested).toEqual([]);
  });
});

describe("the monitoring's level", () => {
  it("shows on one press from any other level, and hides on the next", async () => {
    const { prepareOverlay, toggleMonitoring } = await overlay();
    prepareOverlay();
    steam.report(FULL);

    expect(toggleMonitoring()).toBe(true);
    toggleMonitoring();
    toggleMonitoring();

    expect(steam.requested).toEqual([BASIC, HIDDEN, BASIC]);
  });

  it("hides on a press when Steam already shows it", async () => {
    const { prepareOverlay, toggleMonitoring } = await overlay();
    prepareOverlay();
    steam.report(BASIC);

    toggleMonitoring();

    expect(steam.requested).toEqual([HIDDEN]);
  });

  it("keeps the level from before the monitoring through the presses", async () => {
    const { hideMonitoring, prepareOverlay, showMonitoring, toggleMonitoring } = await overlay();
    prepareOverlay();
    steam.report(FULL);
    showMonitoring();

    toggleMonitoring();
    toggleMonitoring();
    hideMonitoring();

    expect(steam.requested).toEqual([BASIC, HIDDEN, BASIC, FULL]);
  });

  it("does not switch in a Steam without the store", async () => {
    steam.state.hasStore = false;
    const { toggleMonitoring } = await overlay();

    expect(toggleMonitoring()).toBe(false);
    expect(steam.requested).toEqual([]);
  });

  it("shows, and gives Steam its level back", async () => {
    const { hideMonitoring, overlayLevel, prepareOverlay, showMonitoring } = await overlay();
    prepareOverlay();
    steam.report(FULL);

    showMonitoring();
    expect(overlayLevel.get()).toBe(BASIC);
    hideMonitoring();

    expect(steam.requested).toEqual([BASIC, FULL]);
  });

  it("gives the level back after Steam has restarted", async () => {
    const before = await overlay();
    before.prepareOverlay();
    steam.report(HIDDEN);
    before.showMonitoring();
    vi.resetModules();
    const after = await overlay();
    after.prepareOverlay();
    steam.report(BASIC);

    after.hideMonitoring();

    expect(steam.requested).toEqual([BASIC, HIDDEN]);
  });

  it("does not take a level Steam has not told for a hidden overlay", async () => {
    const { hideMonitoring, showMonitoring } = await overlay();

    showMonitoring();
    hideMonitoring();

    expect(steam.requested).toEqual([BASIC]);
  });

  it("leaves Steam's level where the user has it", async () => {
    const { hideMonitoring, prepareOverlay, showMonitoring } = await overlay();
    prepareOverlay();
    steam.report(BASIC);
    showMonitoring();
    hideMonitoring();
    expect(steam.requested).toEqual([]);

    vi.useFakeTimers();
    steam.report(HIDDEN);
    showMonitoring();
    // Steam has taken it, and then the user moves its slider.
    vi.advanceTimersByTime(2000);
    steam.report(MEDIUM);
    hideMonitoring();

    expect(steam.requested).toEqual([BASIC]);
  });

  it("is unknown until Steam has told", async () => {
    const { overlayLevel, readOverlayLevel } = await overlay();

    await readOverlayLevel();
    expect(overlayLevel.get()).toBeNull();
    steam.report(MINIMAL);
    await readOverlayLevel();

    expect(overlayLevel.get()).toBe(MINIMAL);
  });
});
