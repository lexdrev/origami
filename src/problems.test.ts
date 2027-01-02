// SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
// SPDX-License-Identifier: GPL-3.0-or-later

import { describe, expect, it } from "vitest";

import type { Conflicts, Settings } from "./backend";
import { buttonUnset, gyroProblem, tileProblems, type ProblemSources } from "./problems";

// A clean Bazzite with ORIGAMI just installed.
const fresh: Settings = {
  language: "auto",
  qamTab: true,
  qamTabBefore: 7,
  updateCheck: false,
  qamAssist: null,
  gyroFix: null,
  clockFix: null,
  overlayFix: null,
  lighting: null,
  saturation: null,
  vibration: null,
  triggerRumble: null,
  gameVibration: [],
  armouryCrate: null,
  armouryCrateHold: null,
  manageTdp: true,
  power: { tdp: 17, headroom: true, cpuBoost: null, cpuMaxMhz: null },
  batteryHighTdp: false,
  powerOnBattery: null,
  gamePower: [],
  gameSound: [],
  gameLighting: [],
  gameFans: [],
  fans: null,
  sound: null,
  micEnhancement: false,
  sharpness: null,
  gameSharpness: [],
  fsr4Mark: false,
  monitoring: null,
};

const alone: Conflicts = {
  lighting: null,
  saturation: null,
  vibration: null,
  triggers: null,
  power: null,
  boost: null,
  fans: null,
  sound: null,
  sharpness: null,
  monitoring: null,
};

const sources = (changes: Partial<ProblemSources> = {}): ProblemSources => ({
  settings: fresh,
  running: null,
  conflicts: alone,
  gyro: "wrong",
  triggers: "available",
  buttons: ["armoury_crate", "armoury_crate_hold", "quick_access"],
  steamTdpSlider: false,
  contested: false,
  clockCrackle: null,
  overlayMenu: null,
  sharpnessNotice: false,
  ...changes,
});

const clear = { power: 0, fans: 0, display: 0, gamepad: 0, sound: 0, service: 0, overlay: 0 };

describe("problems on the tiles", () => {
  it("are the four fixes on the Gamepad tile of a clean system", () => {
    expect(tileProblems(sources())).toEqual({ ...clear, gamepad: 4 });
  });

  it("leave what the user set, on or off", () => {
    const settings: Settings = {
      ...fresh,
      qamAssist: false,
      gyroFix: true,
      triggerRumble: { enabled: false, triggers: "right", level: "medium", taps: false },
      armouryCrate: "none",
    };

    expect(tileProblems(sources({ settings, gyro: "fixed" }))).toEqual(clear);
  });

  it("count the triggers the Gamepad screen shows: the running game's own while its profile is active", () => {
    const game = { appId: 1920490, name: "The Outer Worlds" };
    const chosen = { enabled: true, triggers: "both", level: "soft", taps: true } as const;
    const own = { ...game, vibration: null, triggerRumble: chosen, active: true };
    const settings: Settings = { ...fresh, gameVibration: [own] };
    const before = tileProblems(sources()).gamepad;

    expect(tileProblems(sources({ settings, running: game })).gamepad).toBe(before - 1);
    // Its game does not run, or its profile waits: the general triggers, never chosen.
    expect(tileProblems(sources({ settings })).gamepad).toBe(before);
    const waiting: Settings = { ...fresh, gameVibration: [{ ...own, active: false }] };
    expect(tileProblems(sources({ settings: waiting, running: game })).gamepad).toBe(before);
    // A profile made before the triggers were chosen leaves them unset for its game too.
    const unset: Settings = { ...settings, triggerRumble: chosen, gameVibration: [{ ...own, triggerRumble: null }] };
    expect(tileProblems(sources({ settings: unset })).gamepad).toBe(before - 1);
    expect(tileProblems(sources({ settings: unset, running: game })).gamepad).toBe(before);
  });

  it("count only what the console has and what is known", () => {
    expect(tileProblems(sources({ triggers: "unavailable", gyro: "fixed_in_system" })).gamepad).toBe(2);
    expect(tileProblems(sources({ triggers: null, gyro: null })).gamepad).toBe(2);
  });

  it("count other plugins that own a feature, a plugin that owns both vibrations once", () => {
    const conflicts: Conflicts = {
      lighting: "Lighting Plugin",
      saturation: "Saturation Plugin",
      vibration: "Rumble Plugin",
      triggers: "Rumble Plugin",
      power: "Power Plugin",
      boost: "Power Plugin",
      fans: "Power Plugin",
      sound: "Sound Plugin",
      sharpness: "Sharpness Plugin",
      monitoring: "Overlay Plugin",
    };

    expect(tileProblems(sources({ conflicts }))).toEqual({
      power: 1,
      fans: 1,
      display: 2,
      gamepad: 4,
      sound: 1,
      service: 1,
      overlay: 1,
    });
    expect(tileProblems(sources({ conflicts: { ...alone, triggers: "Rumble Plugin" } })).gamepad).toBe(4);
  });

  it("count the crackle after sleep on the Sound tile until the user decides", () => {
    expect(tileProblems(sources({ clockCrackle: true })).sound).toBe(1);
    expect(tileProblems(sources({ clockCrackle: true, settings: { ...fresh, clockFix: false } })).sound).toBe(0);
    expect(tileProblems(sources({ clockCrackle: false })).sound).toBe(0);
    expect(tileProblems(sources({ clockCrackle: null })).sound).toBe(0);
  });

  it("count a plugin that holds the CPU boost alone on the Power tile", () => {
    expect(tileProblems(sources({ conflicts: { ...alone, boost: "Ally Fix" } })).power).toBe(1);
  });

  it("count what fights ORIGAMI over the TDP while it keeps it", () => {
    expect(tileProblems(sources({ steamTdpSlider: true, contested: true })).power).toBe(2);
    const steamSets = { ...fresh, manageTdp: false };
    expect(tileProblems(sources({ settings: steamSets, steamTdpSlider: true, contested: true })).power).toBe(0);
  });

  it("count the TDP left to Steam by restoring until the user decides", () => {
    const restored = { ...fresh, manageTdp: null };
    expect(tileProblems(sources({ settings: restored, steamTdpSlider: true, contested: true })).power).toBe(1);
    // Another plugin owns the power, and its own block already says so.
    const owned = { ...alone, power: "Power Plugin" };
    expect(tileProblems(sources({ settings: restored, conflicts: owned })).power).toBe(1);
  });
});

describe("problems of the buttons", () => {
  it("count only the buttons ORIGAMI may drive on the model", () => {
    // The ROG Ally X: the system opens the quick access menu with its Armoury Crate button.
    expect(tileProblems(sources({ buttons: ["quick_access"] })).gamepad).toBe(3);
    // The ROG Ally: both its buttons are the system's.
    expect(tileProblems(sources({ buttons: [] })).gamepad).toBe(2);
    // Not known yet: neither counts.
    expect(tileProblems(sources({ buttons: null })).gamepad).toBe(2);
  });

  it("count the system's overlay menu where there is one, until the user decides", () => {
    const before = tileProblems(sources()).gamepad;
    expect(tileProblems(sources({ overlayMenu: false })).gamepad).toBe(before);
    expect(tileProblems(sources({ overlayMenu: true })).gamepad).toBe(before + 1);
    for (const overlayFix of [true, false]) {
      const settings = { ...fresh, overlayFix };
      expect(tileProblems(sources({ settings, overlayMenu: true })).gamepad).toBe(before);
    }
  });
});

describe("red fixes", () => {
  it("show another program's gyroscope axes, and the fix only until it is set", () => {
    expect(gyroProblem("foreign", true)).toBe(true);
    expect(gyroProblem("wrong", null)).toBe(true);
    expect(gyroProblem("wrong", false)).toBe(false);
    expect(gyroProblem("fixed_in_system", null)).toBe(false);
  });

  it("show the Armoury Crate button until either press is chosen", () => {
    expect(buttonUnset(null, null)).toBe(true);
    expect(buttonUnset("none", null)).toBe(false);
    expect(buttonUnset(null, "origami")).toBe(false);
  });

  it("count a game whose launch options keep the sharpness until its screen has said so", () => {
    expect(tileProblems(sources({ sharpnessNotice: true })).service).toBe(1);
    expect(tileProblems(sources({ sharpnessNotice: false })).service).toBe(0);
    // A plugin that owns the sharpness everywhere is counted once, and for as long as it is enabled.
    const owned = { ...alone, sharpness: "Sharpness Plugin" };
    expect(tileProblems(sources({ sharpnessNotice: true, conflicts: owned })).service).toBe(1);
    expect(tileProblems(sources({ sharpnessNotice: false, conflicts: owned })).service).toBe(1);
  });
});
