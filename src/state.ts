// SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
// SPDX-License-Identifier: GPL-3.0-or-later

import {
  backend,
  type Change,
  type Conflicts,
  type Fsr4State,
  type GyroState,
  type HeldPower,
  type Info,
  type Lighting,
  type MonitoringState,
  type Settings,
  type CleanupScan,
  type SharpnessState,
  type Storage,
  type SoundState,
  type Telemetry,
  type TriggerState,
  type VideoMemory,
} from "./backend";
import { turnOffEverywhere } from "./fsr4Steam";
import { profileOf, withLighting } from "./gameProfiles";
import { messagesFor, resolveLanguage, type Language, type Messages } from "./i18n";
import { DEFAULT_LIGHTING } from "./lighting";
import { readSteamLanguage } from "./steam";
import { createStore, errorMessage, latestOnly, useStore, type Loadable, type Store } from "./store";

export const info = createStore<Loadable<Info>>({ status: "loading" });
export const settings = createStore<Loadable<Settings>>({ status: "loading" });
export const changes = createStore<Loadable<Change[]>>({ status: "loading" });
export const telemetry = createStore<Loadable<Telemetry>>({ status: "loading" });
export const conflicts = createStore<Loadable<Conflicts>>({ status: "loading" });
export const gyro = createStore<Loadable<GyroState>>({ status: "loading" });
export const triggerState = createStore<Loadable<TriggerState>>({ status: "loading" });
export const heldPower = createStore<Loadable<HeldPower>>({ status: "loading" });
export const soundState = createStore<Loadable<SoundState>>({ status: "loading" });
export const sharpnessState = createStore<Loadable<SharpnessState>>({ status: "loading" });
export const storage = createStore<Loadable<Storage>>({ status: "loading" });
export const cleanupScan = createStore<Loadable<CleanupScan>>({ status: "loading" });
export const fsr4State = createStore<Loadable<Fsr4State>>({ status: "loading" });
export const monitoringState = createStore<Loadable<MonitoringState>>({ status: "loading" });
export const videoMemory = createStore<Loadable<VideoMemory | null>>({ status: "loading" });
export const steamLanguage = createStore<Language>("en");
/** The last failed action, shown until the next one succeeds. */
export const actionError = createStore<string | null>(null);

async function load<T>(store: Store<Loadable<T>>, request: () => Promise<T>): Promise<void> {
  try {
    store.set({ status: "ready", value: await request() });
  } catch (error) {
    store.set({ status: "failed", error: errorMessage(error) });
  }
}

export async function loadAll(): Promise<void> {
  await Promise.all([
    load(info, backend.getInfo),
    load(settings, backend.getSettings),
    load(changes, backend.getChanges),
    readSteamLanguage().then(steamLanguage.set, (error: unknown) => {
      // English stays in place; the plugin still works.
      console.warn("ORIGAMI: cannot read the Steam language", error);
    }),
  ]);
}

function languageOf(current: Loadable<Settings>, steam: Language): Language {
  return resolveLanguage(current.status === "ready" ? current.value.language : "auto", steam);
}

/** Interface language: the setting, or the Steam language when the setting is "auto". */
export function useLanguage(): Language {
  return languageOf(useStore(settings), useStore(steamLanguage));
}

/** The interface messages outside React, such as for notifications. */
export function currentMessages(): Messages {
  return messagesFor(languageOf(settings.get(), steamLanguage.get()));
}

export function refreshTelemetry(): Promise<void> {
  return load(telemetry, backend.getTelemetry);
}

/** The limits ORIGAMI holds follow the charger and other writers, so they are read with the telemetry. */
export function refreshHeldPower(): Promise<void> {
  return load(heldPower, backend.getPower);
}

/** How full the video memory is, which changes all the time, so the Power screen asks again and again. */
export function refreshVideoMemory(): Promise<void> {
  return load(videoMemory, backend.getVideoMemory);
}

/** InputPlumber's device files change with updates and other programs, so this is read when the screen opens. */
export function refreshGyro(): Promise<void> {
  return load(gyro, backend.getGyro);
}

/** The controller can be missing for a moment, so this is read when the screen opens. */
export function refreshTriggerState(): Promise<void> {
  return load(triggerState, backend.getTriggerState);
}

/**
 * Other plugins can be switched on and off at any time, so this is read when a screen opens and
 * when Decky's plugins change; asked, the backend hands over or takes back what changed.
 */
export function refreshConflicts(): Promise<void> {
  return load(conflicts, backend.getConflicts);
}

/** Headphones come and go and PipeWire restarts, so this is read when the screens showing it open. */
export function refreshSound(): Promise<void> {
  return load(soundState, backend.getSound);
}

/** Whether the running game has the sharpening layer; games start and end while the screen is open. */
export function refreshSharpness(): Promise<void> {
  return load(sharpnessState, backend.getSharpness);
}

/** Whether the user has a level 2 of their own; a file of theirs, so this is read when its screen opens. */
export function refreshMonitoring(): Promise<void> {
  return load(monitoringState, backend.getMonitoring);
}

/** The free space, for the Service tile where it has nothing else to show. */
export function refreshStorage(): Promise<void> {
  return load(storage, backend.getStorage);
}

/** Measures Steam's folders again; the list shown stays until the new one is there. */
export function refreshCleanup(): Promise<void> {
  return load(cleanupScan, backend.scanCleanup);
}

/**
 * What FSR 4 has to work with and what it does in the games that run. The games are looked for when
 * the screen opens (scanFsr4), which takes a while: an answer that came without them keeps the list
 * shown.
 */
export async function refreshFsr4(): Promise<void> {
  try {
    const value = await backend.getFsr4();
    const shown = fsr4State.get();
    // The look for the games failed: its error stays until the next look.
    if (value.games === null && shown.status === "failed") return;
    const games = value.games ?? (shown.status === "ready" ? shown.value.games : null);
    fsr4State.set({ status: "ready", value: { ...value, games } });
  } catch (error) {
    fsr4State.set({ status: "failed", error: errorMessage(error) });
  }
}

/** Looks anew for the games that can run FSR 4 and for the Proton builds. */
export function scanFsr4(): Promise<void> {
  return load(fsr4State, backend.scanFsr4);
}

/** What ORIGAMI changed follows every setting, so this is read when a screen showing it opens. */
export function refreshChanges(): Promise<void> {
  return load(changes, backend.getChanges);
}

/**
 * Asks for the system's versions again while InputPlumber's is unknown: it restarts as the gyroscope
 * fix is written, and a plugin started right then could not ask it. Runs as the screen that shows
 * the versions opens; what is known stays while the backend does not answer.
 */
export function refreshVersions(): Promise<void> {
  return refreshInfo((known) => known.versions.inputplumber === null);
}

/**
 * Asks again for the system's overlay menu while it is not there: at boot it starts beside Steam,
 * and with it the Armoury Crate button shows no keyboard. Runs as the screens of the button open.
 */
export function refreshOverlayMenu(): Promise<void> {
  return refreshInfo((known) => !known.overlayMenu);
}

async function refreshInfo(needed: (known: Info) => boolean): Promise<void> {
  const known = info.get();
  if (known.status !== "ready" || !needed(known.value)) return;
  await backend.getInfo().then(
    (value) => {
      info.set({ status: "ready", value });
    },
    () => undefined,
  );
}

/** Loads again what failed to load: the backend may have started late. Runs as the plugin opens. */
export async function reloadFailed(): Promise<void> {
  await Promise.all([
    info.get().status === "failed" && load(info, backend.getInfo),
    settings.get().status === "failed" && load(settings, backend.getSettings),
    changes.get().status === "failed" && load(changes, backend.getChanges),
  ]);
}

function reloadSettings(): Promise<void> {
  return load(settings, backend.getSettings);
}

/** Runs a user's action; a failure shows until the next action succeeds. False when it failed. */
async function act(action: () => Promise<unknown>): Promise<boolean> {
  try {
    await action();
    actionError.set(null);
    return true;
  } catch (error) {
    actionError.set(errorMessage(error));
    return false;
  }
}

/**
 * Gives the system back as it was before ORIGAMI and unsets its fixes; the plugin stays. The games
 * with FSR 4 go first: their Proton builds and launch options are Steam's, which the backend
 * cannot reach.
 */
export function restoreAll(): Promise<boolean> {
  return act(async () => {
    const plugin = info.get();
    if (plugin.status === "ready" && plugin.value.fsr4) await turnOffEverywhere();
    settings.set({ status: "ready", value: await backend.restoreAll() });
    await Promise.all([refreshChanges(), refreshGyro(), refreshHeldPower(), refreshSound(), refreshSharpness()]);
  });
}

/** Has the next start of the console set `sizeGb` apart for the graphics; 0 leaves it to the firmware. */
export function setVideoMemory(sizeGb: number): Promise<boolean> {
  return act(async () => {
    videoMemory.set({ status: "ready", value: await backend.setVideoMemory(sizeGb) });
  });
}

/** Shows lighting on the rings without saving it. */
export function previewLighting(lighting: Lighting): Promise<boolean> {
  return act(() => backend.previewLighting(lighting));
}

/**
 * Rumbles the handles for a moment at the strength the screen shows: the own one of the game
 * `shownGame` while its profile is active, else the general one.
 */
export function testVibration(shownGame: number | null): Promise<boolean> {
  return act(() => backend.testVibration(shownGame));
}

/** Rumbles the triggers the screen shows for a moment, as a game's full rumble would. */
export function testTriggerRumble(shownGame: number | null): Promise<boolean> {
  return act(() => backend.testTriggerRumble(shownGame));
}

/** Saves settings changes; the backend keeps only what the hardware took. */
export function updateSettings(changes: Partial<Settings>): Promise<boolean> {
  return act(async () => {
    settings.set({ status: "ready", value: await backend.updateSettings(changes) });
  });
}

/**
 * A setting shown at once and saved in the background, so a slider follows a held D-pad. Quick
 * changes save only the newest value, and the backend's answer is shown only while no newer value
 * waits: an answer for a value the user has left would move the slider back. A refused value brings
 * the saved settings back.
 */
function liveSetting<K extends keyof Settings>(key: K, after?: () => Promise<void>) {
  const saver = latestOnly(async (value: Settings[K]) => {
    try {
      const saved = await backend.updateSettings({ [key]: value });
      actionError.set(null);
      if (!saver.waiting()) settings.set({ status: "ready", value: saved });
    } catch (error) {
      actionError.set(errorMessage(error));
      if (!saver.waiting()) await reloadSettings();
    }
    await after?.();
  });
  return (value: Settings[K]): void => {
    const current = settings.get();
    if (current.status !== "ready") return;
    settings.set({ status: "ready", value: { ...current.value, [key]: value } });
    saver.send(value);
  };
}

/** Saves the vibration strength. */
export const setVibration = liveSetting("vibration");
/** Saves the trigger rumble. */
export const setTriggerRumble = liveSetting("triggerRumble");
/** Saves the games' own vibration; the running game's goes to the controller at once. */
export const setGameVibration = liveSetting("gameVibration");
/** Saves the power settings; the limits ORIGAMI holds follow them. */
export const setPower = liveSetting("power", refreshHeldPower);
/** Saves the battery's own power settings; null and switched off, the charger's hold on both supplies. */
export const setPowerOnBattery = liveSetting("powerOnBattery", refreshHeldPower);
/** Saves the fan curve. */
export const setFans = liveSetting("fans");
/** Saves the games' own fan curves; the running game's goes to the fans at once. */
export const setGameFans = liveSetting("gameFans");
/** Saves the speaker sound; the filter takes it at once. */
export const setSound = liveSetting("sound", refreshSound);
/** Saves the games' own sounds; the running game's goes into the filter at once. */
export const setGameSound = liveSetting("gameSound", refreshSound);
/** Saves the games' own power settings; the limits held follow them too. */
export const setGamePower = liveSetting("gamePower", refreshHeldPower);
/** Saves the sharpness; a game takes it as it starts. */
export const setSharpness = liveSetting("sharpness", refreshSharpness);
/** Saves the monitoring; the overlay shows it a moment later, and the state tells whether it can. */
export const setMonitoring = liveSetting("monitoring", refreshMonitoring);
/** Saves the games' own sharpness. */
export const setGameSharpness = liveSetting("gameSharpness", refreshSharpness);
/** Saves the stick lighting; the rings follow it, and its brightness slider follows a held D-pad. */
export const setLighting = liveSetting("lighting");
/** Saves the games' own lighting; the running game's goes to the rings at once. */
export const setGameLighting = liveSetting("gameLighting");

/**
 * Switches the stick lighting on or off; it comes on as ORIGAMI's default the first time. While the
 * game Steam runs (`runningAppId`) has its own lighting, that is the one on the rings, and the one
 * switched.
 */
export function toggleLighting(runningAppId: number | null): Promise<boolean> {
  const current = settings.get();
  if (current.status !== "ready") {
    // Pressed before the settings loaded: the error says so, not whatever failed before.
    actionError.set(currentMessages().errors.backend);
    return Promise.resolve(false);
  }
  const { lighting, gameLighting } = current.value;
  const own = runningAppId === null ? undefined : profileOf(gameLighting, runningAppId);
  if (own?.active === true) {
    const switched = { ...own.lighting, enabled: !own.lighting.enabled };
    return updateSettings({ gameLighting: withLighting(gameLighting, own.appId, switched) });
  }
  return updateSettings({ lighting: { ...(lighting ?? DEFAULT_LIGHTING), enabled: !(lighting?.enabled ?? false) } });
}
