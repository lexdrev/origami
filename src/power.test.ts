// SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
// SPDX-License-Identifier: GPL-3.0-or-later

import { afterEach, describe, expect, it, vi } from "vitest";

import { en } from "./i18n/en";
import { ru } from "./i18n/ru";
import type { CpuRange, Power } from "./backend";
import {
  batteryTakesMore,
  batteryTexts,
  capChoices,
  highestTdp,
  limitsFor,
  powerOn,
  presetOf,
  steamTdpSlider,
  supplyInUse,
  tdpScale,
  tdpTop,
  watchSteamTdpLimit,
  type PowerSets,
} from "./power";

// The backend and Steam's performance store, which exist only inside Steam.
const fake = vi.hoisted(() => {
  const state: { steam: boolean | null; reported: boolean[] } = { steam: null, reported: [] };
  return state;
});

vi.mock("./backend", () => ({
  backend: {
    setSteamTdpLimit: (on: boolean) => {
      fake.reported.push(on);
      return Promise.resolve();
    },
  },
}));

vi.mock("./steam", () => ({ readSteamTdpSlider: () => fake.steam }));

afterEach(() => {
  vi.useRealTimers();
  fake.steam = null;
  fake.reported = [];
  steamTdpSlider.set(null);
});

const NBSP = "\u00a0";

describe("power", () => {
  it("knows the presets by their watts, and any other TDP as custom", () => {
    expect(presetOf(17)?.id).toBe("balance");
    expect(presetOf(25)?.id).toBe("turbo");
    expect(presetOf(20)).toBeUndefined();
  });

  it("shows the factory's headroom above the TDP, within what the firmware takes", () => {
    expect(limitsFor({ tdp: 17, headroom: true, cpuBoost: null, cpuMaxMhz: null })).toEqual({ spl: 17, sppt: 21, fppt: 26 });
    expect(limitsFor({ tdp: 35, headroom: true, cpuBoost: null, cpuMaxMhz: null })).toEqual({ spl: 35, sppt: 39, fppt: 44 });
    expect(limitsFor({ tdp: 7, headroom: true, cpuBoost: null, cpuMaxMhz: null })).toEqual({ spl: 7, sppt: 13, fppt: 19 });
  });

  it("without the headroom keeps all three at the TDP above the firmware's lowest", () => {
    expect(limitsFor({ tdp: 20, headroom: false, cpuBoost: null, cpuMaxMhz: null })).toEqual({ spl: 20, sppt: 20, fppt: 20 });
    expect(limitsFor({ tdp: 10, headroom: false, cpuBoost: null, cpuMaxMhz: null })).toEqual({ spl: 10, sppt: 13, fppt: 19 });
  });

  it("tells the charge and the capacity, and on the battery how long it lasts and what it loses", () => {
    const battery = { percent: 54, charging: false, minutesLeft: 110, untilPct: 10, drainW: 29.44, capacityPct: 93 };

    expect(batteryTexts(battery, ru)).toEqual({
      percent: "54%",
      charging: false,
      capacity: "93%",
      left: { time: `~1${NBSP}ч${NBSP}50${NBSP}мин`, until: `до${NBSP}10%` },
      drain: `29,4${NBSP}Вт`,
    });
    expect(batteryTexts({ ...battery, minutesLeft: 12, untilPct: 0 }, en).left).toEqual({
      time: `~12${NBSP}min`,
      until: `to${NBSP}0%`,
    });
  });

  it("tells no time on the charger, or while the backend has none", () => {
    const charging = { percent: 68, charging: true, minutesLeft: null, untilPct: null, drainW: null, capacityPct: 93 };

    expect(batteryTexts(charging, en)).toEqual({ percent: "68%", charging: true, capacity: "93%", left: null, drain: null });
    expect(batteryTexts({ ...charging, percent: null, charging: false, capacityPct: null }, en)).toEqual({
      percent: "—",
      charging: false,
      capacity: null,
      left: null,
      drain: null,
    });
  });
});

describe("Steam's TDP slider", () => {
  it("reaches the backend once at the start and then only when it is switched", async () => {
    vi.useFakeTimers();
    fake.steam = false;
    const stop = watchSteamTdpLimit();
    await vi.advanceTimersByTimeAsync(6000);
    expect(fake.reported).toEqual([false]);

    fake.steam = true;
    await vi.advanceTimersByTimeAsync(500);
    expect(fake.reported).toEqual([false, true]);
    expect(steamTdpSlider.get()).toBe(true);

    stop();
    fake.steam = false;
    await vi.advanceTimersByTimeAsync(4000);
    expect(fake.reported).toEqual([false, true]);
  });

  it("counts as off where Steam has no store ORIGAMI knows", async () => {
    vi.useFakeTimers();
    const stop = watchSteamTdpLimit();
    await vi.advanceTimersByTimeAsync(0);
    stop();

    expect(fake.reported).toEqual([false]);
    expect(steamTdpSlider.get()).toBeNull();
  });
});

describe("the top of the TDP scale", () => {
  const allyX = { onBattery: true, tdpTopW: 35, batteryTdpTopW: 35 };
  const rogAlly = { onBattery: true, tdpTopW: 25, batteryTdpTopW: 25 };

  it("ends where the firmware does", () => {
    expect(tdpTop(allyX)).toBe(35);
    expect(tdpTop({ onBattery: false, tdpTopW: 30, batteryTdpTopW: 25 })).toBe(30);
    expect(tdpTop(null)).toBe(35);
    expect(tdpTop({ onBattery: false, tdpTopW: null, batteryTdpTopW: null })).toBe(35);
  });

  it("holds 25 W on the battery until more is allowed, where the battery takes more", () => {
    expect(highestTdp(allyX, false)).toBe(25);
    expect(highestTdp(allyX, true)).toBe(35);
    expect(highestTdp({ ...allyX, onBattery: false }, false)).toBe(35);
    expect(batteryTakesMore(allyX)).toBe(true);
  });

  it("has nothing to allow on a battery that takes 25 W at most", () => {
    expect(batteryTakesMore(rogAlly)).toBe(false);
    expect(batteryTakesMore({ onBattery: false, tdpTopW: 30, batteryTdpTopW: 25 })).toBe(false);
    expect(highestTdp(rogAlly, false)).toBe(25);
    expect(batteryTakesMore({ onBattery: false, tdpTopW: 35, batteryTdpTopW: null })).toBe(true);
  });
});

// The Z2 Extreme of the Ally X, and the Z1 Extreme of the first ROG Ally.
const z2: CpuRange = { nominalMhz: 2000, topMhz: 5091 };
const z1: CpuRange = { nominalMhz: 3301, topMhz: 5135 };

describe("the frequency caps under the boost", () => {
  it("are round ones well inside the range the boost adds", () => {
    expect(capChoices(z2)).toEqual([3000, 3500, 4000, 4500]);
    // The ROG Ally runs at 3.3 GHz without the boost: a cap of 3.5 GHz would change nothing.
    expect(capChoices(z1)).toEqual([4000, 4500]);
    // Without the nominal frequency every cap under the top is offered.
    expect(capChoices({ nominalMhz: null, topMhz: 4000 })).toEqual([3000, 3500]);
  });

  it("are none where the CPU does not tell its range", () => {
    expect(capChoices(null)).toEqual([]);
  });
});

describe("the battery's own settings", () => {
  const charger: Power = { tdp: 25, headroom: true, cpuBoost: null, cpuMaxMhz: null };
  const battery: Power = { tdp: 13, headroom: false, cpuBoost: false, cpuMaxMhz: null };
  const plugged = { onBattery: false, tdpTopW: 35, batteryTdpTopW: 35 };
  const unplugged = { onBattery: true, tdpTopW: 35, batteryTdpTopW: 35 };

  it("hold on the battery only while they are switched on", () => {
    const apart: PowerSets = { power: charger, onBattery: { power: battery, active: true } };
    expect(powerOn(apart, "battery")).toBe(battery);
    expect(powerOn(apart, "charger")).toBe(charger);

    // Switched off they wait, and not made yet there is one set for both supplies.
    expect(powerOn({ power: charger, onBattery: { power: battery, active: false } }, "battery")).toBe(charger);
    expect(powerOn({ power: charger, onBattery: null }, "battery")).toBe(charger);
  });

  it("are shown for the supply the console runs from, once that is known", () => {
    expect(supplyInUse(null)).toBeNull();
    expect(supplyInUse(plugged)).toBe("charger");
    expect(supplyInUse(unplugged)).toBe("battery");
  });

  it("have the scale of their own supply, whichever the console runs from", () => {
    // The supply in use: as the one set for both has it.
    expect(tdpScale(plugged, false, "charger")).toEqual({ top: 35, highest: 35 });
    expect(tdpScale(unplugged, false, "battery")).toEqual({ top: 35, highest: 25 });
    expect(tdpScale(unplugged, true, "battery")).toEqual({ top: 35, highest: 35 });

    // The other one: the battery keeps its 25 W on the charger too, the charger has the whole scale.
    expect(tdpScale(plugged, false, "battery")).toEqual({ top: 35, highest: 25 });
    expect(tdpScale({ ...plugged, batteryTdpTopW: 20 }, true, "battery")).toEqual({ top: 20, highest: 20 });
    expect(tdpScale({ ...unplugged, tdpTopW: 30 }, false, "charger")).toEqual({ top: 35, highest: 35 });
    // Before the readings are in the console counts as on the charger.
    expect(tdpScale(null, false, "charger")).toEqual({ top: 35, highest: 35 });
  });
});
