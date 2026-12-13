// SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
// SPDX-License-Identifier: GPL-3.0-or-later

import type { Cloud } from "./cleanup";

// What Steam's own interface knows of a game by its app id, installed or not.

type AppDetails = Parameters<Parameters<typeof window.SteamClient.Apps.RegisterForAppDetails>[1]>[0];

/** Steam gives its shortcuts to non-Steam games ids from here up; the games of its store are below. */
const FIRST_SHORTCUT_ID = 2 ** 31;

/** Whether the id is of a shortcut to a non-Steam game. */
export function isShortcut(appId: number): boolean {
  return appId >= FIRST_SHORTCUT_ID;
}

/**
 * Sets a game's launch options. A shortcut's are told with a game's, in `strLaunchOptions`, but set
 * by a call of their own, as Steam's own properties do it.
 */
export function setLaunchOptions(appId: number, options: string): void {
  const { Apps } = window.SteamClient;
  if (isShortcut(appId)) Apps.SetShortcutLaunchOptions(appId, options);
  else Apps.SetAppLaunchOptions(appId, options);
}

/** The game's name as the library shows it; null for a game Steam does not know. */
export function steamName(appId: number): string | null {
  const name = window.appStore.GetAppOverviewByAppID(appId)?.display_name;
  return name === undefined || name === "" ? null : name;
}

/** The game's details as Steam has them now; null when Steam does not answer in time. */
export function appDetails(appId: number, waitMs: number): Promise<AppDetails | null> {
  return appDetailsWhen(appId, () => true, waitMs);
}

/**
 * How often the details are asked for anew while a change is waited for. Steam tells a watcher of
 * a shortcut's new Proton build too early, with the build the shortcut had, and not again: only a
 * watcher registered after the change learns of it (seen on the console, 2026-12-13).
 */
const ASK_AGAIN_MS = 250;

/**
 * The game's details once they pass `test`: Steam tells them at once and again after most changes,
 * and they are asked for anew meanwhile, so this waits for a change to be taken. Null when they do
 * not pass in time.
 */
export function appDetailsWhen(
  appId: number,
  test: (details: AppDetails) => boolean,
  waitMs: number,
): Promise<AppDetails | null> {
  return new Promise((resolve) => {
    const asked: { answered?: true; registration?: { unregister: () => void } } = {};
    const answer = (details: AppDetails | null) => {
      if (asked.answered) return;
      asked.answered = true;
      clearTimeout(timer);
      clearInterval(again);
      asked.registration?.unregister();
      resolve(details);
    };
    const ask = () => {
      asked.registration?.unregister();
      const registration = window.SteamClient.Apps.RegisterForAppDetails(appId, (details) => {
        if (test(details)) answer(details);
      });
      // Steam may answer before the registration is returned.
      if (asked.answered) registration.unregister();
      else asked.registration = registration;
    };
    const timer = setTimeout(() => {
      answer(null);
    }, waitMs);
    const again = setInterval(ask, ASK_AGAIN_MS);
    ask();
  });
}

/** How long Steam may take to tell of a game's cloud; it answers at once for a game it knows. */
const CLOUD_WAIT_MS = 1000;

/** Whether Steam keeps the game's saves in its cloud, for this game and this account. */
export async function cloudSaves(appId: number): Promise<Cloud> {
  const details = await appDetails(appId, CLOUD_WAIT_MS);
  if (details === null) return "unknown";
  return details.bCloudAvailable && details.bCloudEnabledForApp && details.bCloudEnabledForAccount ? "cloud" : "local";
}
