// SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
// SPDX-License-Identifier: GPL-3.0-or-later

import { describe, expect, it } from "vitest";

import type {
  FanCurve,
  GameFans,
  GameLighting,
  GamePower,
  GameSharpness,
  GameSound,
  GameVibration,
  Lighting,
  Power,
  Sharpness,
  Sound,
  TriggerRumble,
  Vibration,
} from "./backend";
import {
  chooseOwn,
  chooseOwnFans,
  chooseOwnLighting,
  chooseOwnSharpness,
  chooseOwnSound,
  chooseOwnVibration,
  fansFor,
  fansSummary,
  lightingFor,
  lightingSummary,
  profileOf,
  sharpnessFor,
  sharpnessSummary,
  soundFor,
  soundSummary,
  summary,
  vibrationFor,
  vibrationSummary,
  withFans,
  withLighting,
  withBatteryPower,
  withPower,
  withSharpness,
  withSound,
  withVibration,
  without,
} from "./gameProfiles";
import { en } from "./i18n/en";
import { ru } from "./i18n/ru";

const NBSP = "\u00a0";
const general: Power = { tdp: 17, headroom: true, cpuBoost: false, cpuMaxMhz: null };
const game = { appId: 1920490, name: "The Outer Worlds" };
const other: GamePower = { appId: 7, name: "Other", power: { tdp: 25, headroom: true, cpuBoost: null, cpuMaxMhz: null }, active: true, onBattery: null };

describe("game profiles", () => {
  it("start as a copy of the general settings the first time the game is picked", () => {
    const made = { ...game, power: general, active: true, onBattery: null };
    expect(chooseOwn([other], game, general, true)).toEqual([other, made]);
    // The battery's own settings are copied with the charger's.
    const apart = { power: { ...general, tdp: 13 }, active: true };
    expect(chooseOwn([], game, general, true, apart)).toEqual([{ ...made, onBattery: apart }]);
    // Keeping the general settings for a game without a profile makes none.
    expect(chooseOwn([other], game, general, false)).toEqual([other]);
  });

  it("wait with their values while the game runs the general settings", () => {
    const own = { ...game, power: { tdp: 13, headroom: false, cpuBoost: true, cpuMaxMhz: null }, active: true, onBattery: null };

    const waiting = chooseOwn([own, other], game, general, false);
    expect(profileOf(waiting, game.appId)).toEqual({ ...own, active: false });
    expect(chooseOwn(waiting, game, general, true)).toEqual([own, other]);
  });

  it("change and go one game at a time", () => {
    const own = { ...game, power: general, active: true, onBattery: null };
    const faster = { ...general, tdp: 25 };
    const apart = { power: { ...general, tdp: 13 }, active: true };

    expect(withPower([own, other], game.appId, faster)).toEqual([{ ...own, power: faster }, other]);
    expect(withBatteryPower([own, other], game.appId, apart)).toEqual([{ ...own, onBattery: apart }, other]);
    expect(without([own, other], game.appId)).toEqual([other]);
  });

  it("sum up a profile for the list", () => {
    expect(summary({ tdp: 15, headroom: true, cpuBoost: true, cpuMaxMhz: null }, ru)).toBe(
      `TDP${NBSP}15${NBSP}Вт · CPU${NBSP}буст${NBSP}вкл · буст${NBSP}TDP${NBSP}вкл`,
    );
    // A CPU boost left as it is has nothing to say.
    expect(summary({ tdp: 25, headroom: false, cpuBoost: null, cpuMaxMhz: null }, en)).toBe(
      `TDP${NBSP}25${NBSP}W · TDP${NBSP}boost${NBSP}off`,
    );
  });
});

describe("a game's own sound", () => {
  const generalSound: Sound = { enabled: true, volumeDb: 4, width: "moderate", voices: true, even: false };
  const quiet: GameSound = { appId: 7, name: "Other", sound: { ...generalSound, enabled: false }, active: true };

  it("starts as a copy of the general sound and waits with its values when switched off", () => {
    const made = chooseOwnSound([quiet], game, generalSound, true);
    expect(made).toEqual([quiet, { ...game, sound: generalSound, active: true }]);
    expect(chooseOwnSound([quiet], game, generalSound, false)).toEqual([quiet]);

    const louder = withSound(made, game.appId, { ...generalSound, volumeDb: 6 });
    const waiting = chooseOwnSound(louder, game, generalSound, false);
    expect(profileOf(waiting, game.appId)).toEqual({ ...game, sound: { ...generalSound, volumeDb: 6 }, active: false });
    expect(without(waiting, 7)).toEqual([profileOf(waiting, game.appId)]);
  });

  it("applies while its game runs and its profile is active", () => {
    const own = { ...game, sound: { ...generalSound, voices: false }, active: true };
    const setting = { sound: generalSound, gameSound: [own, { ...quiet, active: false }] };

    expect(soundFor(setting, game)).toEqual(own.sound);
    expect(soundFor(setting, { appId: 7, name: "Other" })).toBe(generalSound);
    expect(soundFor(setting, { appId: 42, name: "No profile" })).toBe(generalSound);
    expect(soundFor(setting, null)).toBe(generalSound);
    // A game can have its own sound while the general one was never switched on.
    expect(soundFor({ sound: null, gameSound: [own] }, game)).toEqual(own.sound);
    expect(soundFor({ sound: null, gameSound: [own] }, null)).toBeNull();
  });

  it("is told in a line as the tile tells it", () => {
    expect(soundSummary(generalSound, ru)).toBe(`+4${NBSP}дБ${NBSP}· объём${NBSP}умеренно${NBSP}· голоса${NBSP}чётче`);
    expect(soundSummary({ ...generalSound, volumeDb: 0, width: "off", voices: false }, en)).toBe(
      `Normal${NBSP}· width${NBSP}off`,
    );
    expect(soundSummary({ ...generalSound, voices: false, even: true }, ru)).toBe(
      `+4${NBSP}дБ${NBSP}· объём${NBSP}умеренно${NBSP}· ровная${NBSP}громкость`,
    );
    expect(soundSummary(quiet.sound, en)).toBe("Off · the system's sound");
  });
});

describe("a game's own fan curve", () => {
  const balance: FanCurve = { enabled: true, points: [0, 10, 25, 40, 55, 75, 100], hold: false, target: 60 };
  const firmware: GameFans = { appId: 7, name: "Other", fans: { ...balance, enabled: false }, active: true };

  it("starts as a copy of the general curve and waits with its values when switched off", () => {
    const made = chooseOwnFans([firmware], game, balance, true);
    expect(made).toEqual([firmware, { ...game, fans: balance, active: true }]);
    expect(chooseOwnFans([firmware], game, balance, false)).toEqual([firmware]);

    const held = withFans(made, game.appId, { ...balance, hold: true, target: 70 });
    const waiting = chooseOwnFans(held, game, balance, false);
    expect(profileOf(waiting, game.appId)).toEqual({ ...game, fans: { ...balance, hold: true, target: 70 }, active: false });
  });

  it("runs the fans while its game runs and its profile is active", () => {
    const own = { ...game, fans: { ...balance, hold: true }, active: true };
    const setting = { fans: balance, gameFans: [own, { ...firmware, active: false }] };

    expect(fansFor(setting, game)).toEqual(own.fans);
    expect(fansFor(setting, { appId: 7, name: "Other" })).toBe(balance);
    expect(fansFor(setting, null)).toBe(balance);
    // A game can have its own curve while the general one was never switched on.
    expect(fansFor({ fans: null, gameFans: [own] }, game)).toEqual(own.fans);
    expect(fansFor({ fans: null, gameFans: [own] }, null)).toBeNull();
  });

  it("is told in a line as the card's head tells it", () => {
    expect(fansSummary(balance, ru)).toBe("Кривая · Баланс");
    expect(fansSummary({ ...balance, hold: true, target: 70 }, en)).toBe(`Target · 70${NBSP}°C`);
    // Switched off, the fans follow the firmware's own curve.
    expect(fansSummary(firmware.fans, ru)).toBe("Кривая · Дефолт");
  });
});

describe("a game's own lighting", () => {
  const spiral: Lighting = { enabled: true, mode: "spiral", left: 0xffd200, right: 0xffd200, speed: "medium", brightness: 70 };
  const red: Lighting = { ...spiral, mode: "static", left: 0xff0000, right: 0xff0000 };
  const dark: GameLighting = { appId: 7, name: "Other", lighting: { ...spiral, enabled: false }, active: true };

  it("starts as a copy of the general lighting and waits with its values when switched off", () => {
    const made = chooseOwnLighting([dark], game, spiral, true);
    expect(made).toEqual([dark, { ...game, lighting: spiral, active: true }]);
    expect(chooseOwnLighting([dark], game, spiral, false)).toEqual([dark]);

    const waiting = chooseOwnLighting(withLighting(made, game.appId, red), game, spiral, false);
    expect(profileOf(waiting, game.appId)).toEqual({ ...game, lighting: red, active: false });
  });

  it("is on the rings while its game runs and its profile is active", () => {
    const own = { ...game, lighting: red, active: true };
    const setting = { lighting: spiral, gameLighting: [own, { ...dark, active: false }] };

    expect(lightingFor(setting, game)).toBe(red);
    expect(lightingFor(setting, { appId: 7, name: "Other" })).toBe(spiral);
    expect(lightingFor(setting, null)).toBe(spiral);
    // A game can have its own lighting while the general one was never set.
    expect(lightingFor({ lighting: null, gameLighting: [own] }, game)).toBe(red);
    expect(lightingFor({ lighting: null, gameLighting: [own] }, null)).toBeNull();
  });

  it("is told in a line: the mode, its colour and the brightness", () => {
    expect(lightingSummary(red, ru)).toBe("Цвет · Красный · 70%");
    expect(lightingSummary({ ...red, mode: "breathing", right: 0x123456, brightness: 100 }, en)).toBe(
      "Breathe · Custom · 100%",
    );
    // Rainbow and spiral bring their own colours and dim by the controller's three levels.
    expect(lightingSummary(spiral, ru)).toBe("Спираль · Средняя");
    expect(lightingSummary(dark.lighting, en)).toBe("Off");
  });
});

describe("a game's own vibration", () => {
  const middle: Vibration = { enabled: true, left: 50, right: 50 };
  const taps: TriggerRumble = { enabled: true, triggers: "both", level: "medium", taps: true };
  const general = { vibration: middle, triggerRumble: null };
  const still: GameVibration = {
    appId: 7,
    name: "Other",
    vibration: { ...middle, enabled: false },
    triggerRumble: null,
    active: true,
  };

  it("starts as a copy of the general one, the handles and the triggers, and waits when switched off", () => {
    const made = chooseOwnVibration([still], game, general, true);
    expect(made).toEqual([still, { ...game, vibration: middle, triggerRumble: null, active: true }]);
    expect(chooseOwnVibration([still], game, general, false)).toEqual([still]);
    // Made while the general strength was never set, it leaves the handles to the controller too.
    expect(chooseOwnVibration([], game, { vibration: null, triggerRumble: taps }, true)).toEqual([
      { ...game, vibration: null, triggerRumble: taps, active: true },
    ]);

    // The handles and the triggers change each by itself.
    const strong = withVibration(made, game.appId, { vibration: { ...middle, left: 80, right: 80 } });
    const changed = withVibration(strong, game.appId, { triggerRumble: taps });
    const waiting = chooseOwnVibration(changed, game, general, false);
    expect(profileOf(waiting, game.appId)).toEqual({
      ...game,
      vibration: { ...middle, left: 80, right: 80 },
      triggerRumble: taps,
      active: false,
    });
    expect(profileOf(waiting, 7)).toBe(still);
  });

  it("is what the controller has while its game runs and its profile is active", () => {
    const own = { ...game, vibration: { ...middle, left: 80, right: 80 }, triggerRumble: taps, active: true };
    const setting = { ...general, gameVibration: [own, { ...still, active: false }] };

    expect(vibrationFor(setting, game)).toBe(own);
    expect(vibrationFor(setting, { appId: 7, name: "Other" })).toBe(setting);
    expect(vibrationFor(setting, null)).toBe(setting);
  });

  it("is told in a line: the handles, and the triggers where the console has them", () => {
    const own = { vibration: { ...middle, left: 40, right: 60 }, triggerRumble: taps };
    expect(vibrationSummary(own, true, ru)).toBe(`Ручки 40 / 60% · триггеры${NBSP}толчками`);
    expect(vibrationSummary(own, false, en)).toBe("Handles 40 / 60%");
    expect(vibrationSummary(still, true, en)).toBe(`The handle motors are silent · triggers${NBSP}off`);
    expect(vibrationSummary({ vibration: null, triggerRumble: null }, false, ru)).toBe("Не задана · по дефолту");
  });
});

describe("a game's own sharpness", () => {
  const general: Sharpness = { enabled: true, strength: 40 };
  const plain: GameSharpness = { appId: 7, name: "Other", sharpness: { ...general, enabled: false }, active: true };

  it("starts as a copy of the general one and waits with its values when switched off", () => {
    const made = chooseOwnSharpness([plain], game, general, true);
    expect(made).toEqual([plain, { ...game, sharpness: general, active: true }]);
    expect(chooseOwnSharpness([plain], game, general, false)).toEqual([plain]);

    const stronger = withSharpness(made, game.appId, { ...general, strength: 70 });
    const waiting = chooseOwnSharpness(stronger, game, general, false);
    expect(profileOf(waiting, game.appId)).toEqual({ ...game, sharpness: { ...general, strength: 70 }, active: false });
  });

  it("decides for its game while it is active", () => {
    const own = { ...game, sharpness: { ...general, strength: 20 }, active: true };
    const setting = { sharpness: general, gameSharpness: [own, { ...plain, active: false }] };

    expect(sharpnessFor(setting, game)).toEqual(own.sharpness);
    expect(sharpnessFor(setting, { appId: 7, name: "Other" })).toBe(general);
    expect(sharpnessFor(setting, null)).toBe(general);
    expect(sharpnessFor({ sharpness: null, gameSharpness: [own] }, null)).toBeNull();
  });

  it("is told in a line of the list", () => {
    expect(sharpnessSummary(general, ru)).toBe(`Сила${NBSP}40%`);
    expect(sharpnessSummary(plain.sharpness, en)).toBe("Off · games as they are");
  });
});
