// SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
// SPDX-License-Identifier: GPL-3.0-or-later

import type {
  BatteryPower,
  FanCurve,
  GameFans,
  GameLighting,
  GamePower,
  GameSharpness,
  GameSound,
  GameVibration,
  Lighting,
  Power,
  Settings,
  Sharpness,
  Sound,
} from "./backend";
import { curveName, heldTarget } from "./fans";
import type { Messages } from "./i18n";
import { withUnit } from "./i18n/format";
import { hasLevels, levelOf, LIGHT_LEVELS, paletteColour, usesColour } from "./lighting";
import { triggerMode } from "./triggers";
import { formatVibration } from "./vibration";

// A game can have power settings, a fan curve, a lighting, a vibration, a sound and a sharpness of
// its own (ORIGAMI.md, game profiles), each with its own switch. The first time the user switches
// a profile on, it starts as a copy of the general settings; switched off, it is kept, waiting,
// until it is switched on again or removed from the list.

/** A game on the Power screen: the one Steam runs, or one picked from the list of profiles. */
export interface Game {
  appId: number;
  name: string;
}

export function profileOf<T extends { appId: number }>(profiles: readonly T[], appId: number): T | undefined {
  return profiles.find((profile) => profile.appId === appId);
}

/**
 * The profiles after the game is set to run with its own settings or with the general ones: a game
 * without a profile gets the one `make` gives when it is first switched on, and none before that.
 */
function choose<T extends { appId: number; active: boolean }>(
  profiles: readonly T[],
  game: Game,
  own: boolean,
  make: () => T,
): T[] {
  if (profileOf(profiles, game.appId) === undefined) return own ? [...profiles, make()] : [...profiles];
  return profiles.map((profile) => (profile.appId === game.appId ? { ...profile, active: own } : profile));
}

/** The profiles after the game is set to run with its own settings or with the general ones. */
export function chooseOwn(
  profiles: readonly GamePower[],
  game: Game,
  general: Power,
  own: boolean,
  onBattery: BatteryPower | null = null,
): GamePower[] {
  return choose(profiles, game, own, () => ({
    appId: game.appId,
    name: game.name,
    power: general,
    active: true,
    onBattery,
  }));
}

export function withPower(profiles: readonly GamePower[], appId: number, power: Power): GamePower[] {
  return profiles.map((profile) => (profile.appId === appId ? { ...profile, power } : profile));
}

export function withBatteryPower(
  profiles: readonly GamePower[],
  appId: number,
  onBattery: BatteryPower | null,
): GamePower[] {
  return profiles.map((profile) => (profile.appId === appId ? { ...profile, onBattery } : profile));
}

export function without<T extends { appId: number }>(profiles: readonly T[], appId: number): T[] {
  return profiles.filter((profile) => profile.appId !== appId);
}

/** What the profile sets, in the words of the Power screen; a boost left as it is has nothing to say. */
export function summary(power: Power, t: Messages): string {
  return [
    `${t.power.tdp}\u00a0${withUnit(String(power.tdp), t.units.watts)}`,
    power.cpuBoost !== null && t.main.boost(power.cpuBoost),
    t.power.tdpBoost(power.headroom),
  ]
    .filter((part) => part !== false)
    .join(" · ");
}

/** The curves after the game is set to run with its own fan curve or with the general one. */
export function chooseOwnFans(profiles: readonly GameFans[], game: Game, general: FanCurve, own: boolean): GameFans[] {
  return choose(profiles, game, own, () => ({ appId: game.appId, name: game.name, fans: general, active: true }));
}

export function withFans(profiles: readonly GameFans[], appId: number, fans: FanCurve): GameFans[] {
  return profiles.map((profile) => (profile.appId === appId ? { ...profile, fans } : profile));
}

/** The curve the fans follow now: the running game's own while it has an active profile, else the general. */
export function fansFor(setting: Pick<Settings, "fans" | "gameFans">, running: Game | null): FanCurve | null {
  const profile = running === null ? undefined : profileOf(setting.gameFans, running.appId);
  return profile?.active === true ? profile.fans : setting.fans;
}

/** What the game's curve sets, in the words of the Fans screen's card. */
export function fansSummary(fans: FanCurve, t: Messages): string {
  const target = heldTarget(fans);
  return target === null ? t.fans.curve(curveName(fans, t)) : t.fans.holds(withUnit(String(target), t.units.celsius));
}

/** The lightings after the game is set to run with its own lighting or with the general one. */
export function chooseOwnLighting(
  profiles: readonly GameLighting[],
  game: Game,
  general: Lighting,
  own: boolean,
): GameLighting[] {
  return choose(profiles, game, own, () => ({ appId: game.appId, name: game.name, lighting: general, active: true }));
}

export function withLighting(profiles: readonly GameLighting[], appId: number, lighting: Lighting): GameLighting[] {
  return profiles.map((profile) => (profile.appId === appId ? { ...profile, lighting } : profile));
}

/** The lighting the rings show now: the running game's own while it has an active profile, else the general. */
export function lightingFor(
  setting: Pick<Settings, "lighting" | "gameLighting">,
  running: Game | null,
): Lighting | null {
  const profile = running === null ? undefined : profileOf(setting.gameLighting, running.appId);
  return profile?.active === true ? profile.lighting : setting.lighting;
}

/** What the game's lighting sets, in the words of the lighting card: the mode, its colour, the brightness. */
export function lightingSummary(lighting: Lighting, t: Messages): string {
  if (!lighting.enabled) return t.display.lightingOff;
  const colour = paletteColour(lighting);
  const level = LIGHT_LEVELS[levelOf(lighting.brightness)];
  return [
    t.display.modes[lighting.mode],
    usesColour(lighting.mode) && (colour === null ? t.display.customColour : t.display.colours[colour.id]),
    hasLevels(lighting.mode) && level !== undefined ? t.display.levels[level.id] : `${lighting.brightness}%`,
  ]
    .filter((part) => part !== false)
    .join(" · ");
}

/** The handles' strength and the triggers' rumble: the general ones, or a game's own. */
export type Rumble = Pick<GameVibration, "vibration" | "triggerRumble">;

/** The vibrations after the game is set to rumble with its own vibration or with the general one. */
export function chooseOwnVibration(
  profiles: readonly GameVibration[],
  game: Game,
  general: Rumble,
  own: boolean,
): GameVibration[] {
  return choose(profiles, game, own, () => ({
    appId: game.appId,
    name: game.name,
    vibration: general.vibration,
    triggerRumble: general.triggerRumble,
    active: true,
  }));
}

export function withVibration(
  profiles: readonly GameVibration[],
  appId: number,
  changes: Partial<Rumble>,
): GameVibration[] {
  return profiles.map((profile) => (profile.appId === appId ? { ...profile, ...changes } : profile));
}

/** How the controller rumbles now: as the running game's own profile has it while that is active, else as the general. */
export function vibrationFor(
  setting: Pick<Settings, "vibration" | "triggerRumble" | "gameVibration">,
  running: Game | null,
): Rumble {
  const profile = running === null ? undefined : profileOf(setting.gameVibration, running.appId);
  return profile?.active === true ? profile : setting;
}

/**
 * What the game's vibration sets, in a line of the list: the handles, and the triggers on a console
 * where ORIGAMI rumbles them.
 */
export function vibrationSummary({ vibration, triggerRumble }: Rumble, triggers: boolean, t: Messages): string {
  const handles =
    vibration === null
      ? t.gamepad.vibrationUnset
      : vibration.enabled
        ? `${t.gamepad.handles} ${formatVibration(vibration, t.gamepad.off)}`
        : t.gamepad.vibrationStill;
  return triggers ? `${handles} · ${t.main.triggers[triggerMode(triggerRumble)]}` : handles;
}

/** The sounds after the game is set to run with its own sound or with the general one. */
export function chooseOwnSound(profiles: readonly GameSound[], game: Game, general: Sound, own: boolean): GameSound[] {
  return choose(profiles, game, own, () => ({ appId: game.appId, name: game.name, sound: general, active: true }));
}

export function withSound(profiles: readonly GameSound[], appId: number, sound: Sound): GameSound[] {
  return profiles.map((profile) => (profile.appId === appId ? { ...profile, sound } : profile));
}

/** The sound that applies now: the running game's own while it has an active profile, else the general. */
export function soundFor(setting: Pick<Settings, "sound" | "gameSound">, running: Game | null): Sound | null {
  const profile = running === null ? undefined : profileOf(setting.gameSound, running.appId);
  return profile?.active === true ? profile.sound : setting.sound;
}

/** What the game's sound sets, in the words of the Sound tile; no line of it begins with a dot. */
export function soundSummary(sound: Sound, t: Messages): string {
  if (!sound.enabled) return t.sound.off;
  return [
    t.sound.volumes[sound.volumeDb],
    t.main.soundWidths[sound.width],
    sound.voices && t.main.soundVoices,
    sound.even && t.main.soundEven,
  ]
    .filter((part) => part !== false)
    .join("\u00a0· ");
}

/** The profiles after the game is set to start with its own sharpness or with the general one. */
export function chooseOwnSharpness(
  profiles: readonly GameSharpness[],
  game: Game,
  general: Sharpness,
  own: boolean,
): GameSharpness[] {
  return choose(profiles, game, own, () => ({ appId: game.appId, name: game.name, sharpness: general, active: true }));
}

export function withSharpness(profiles: readonly GameSharpness[], appId: number, sharpness: Sharpness): GameSharpness[] {
  return profiles.map((profile) => (profile.appId === appId ? { ...profile, sharpness } : profile));
}

/** The sharpness a game starts with: its own while it has an active profile, else the general. */
export function sharpnessFor(
  setting: Pick<Settings, "sharpness" | "gameSharpness">,
  game: Game | null,
): Sharpness | null {
  const profile = game === null ? undefined : profileOf(setting.gameSharpness, game.appId);
  return profile?.active === true ? profile.sharpness : setting.sharpness;
}

/** What the game's sharpness sets, in a line of the list. */
export function sharpnessSummary(sharpness: Sharpness, t: Messages): string {
  return sharpness.enabled ? t.service.summary(sharpness.strength) : t.service.status.off;
}
