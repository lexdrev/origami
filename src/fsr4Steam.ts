// SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
// SPDX-License-Identifier: GPL-3.0-or-later

import { backend, type Fsr4Game, type Fsr4State, type ProtonRelease } from "./backend";
import {
  buildNeed,
  hasFsr4,
  LATEST_BUILD,
  readBuildRelease,
  readSetup,
  withFsr4,
  withoutFsr4,
  type GameSetup,
  type GitHubBuild,
  type SetupDetails,
} from "./fsr4";
import { appDetails, appDetailsWhen, isShortcut, setLaunchOptions, steamName } from "./steamApps";
import { createStore } from "./store";

// FSR 4 in Steam: a game's Proton build and launch options, which only Steam's own interface sets.
// The backend is told of every switch and keeps what the game had, to give it back. A non-Steam
// game goes the same way: its shortcut has a build and launch options as a game of the store has.

/** How long Steam may take to tell of a game; it answers at once for a game it knows. */
const DETAILS_WAIT_MS = 1000;
/** How long Steam may take to show a change of a game's build or launch options. */
const CHANGE_WAIT_MS = 3000;
/** As the update check: long enough for a slow link, and no spinning without one. */
const RELEASE_WAIT_MS = 15_000;

/**
 * The games this Steam can switch. The backend reads the shortcuts of every Steam user of the console,
 * and a shortcut this Steam does not have is another user's.
 */
export function ownGames(games: readonly Fsr4Game[]): Fsr4Game[] {
  return games.filter((game) => !isShortcut(game.appId) || steamName(game.appId) !== null);
}

/** The game's launch options and Proton build as Steam has them now; null when Steam does not answer. */
async function gameSetup(appId: number): Promise<GameSetup | null> {
  const details = await appDetails(appId, DETAILS_WAIT_MS);
  return details === null ? null : readSetup(details);
}

/** The launch options and Proton builds of the games, by app id. */
export async function gameSetups(appIds: number[]): Promise<Record<number, GameSetup | null>> {
  const read = await Promise.all(appIds.map(async (appId) => [appId, await gameSetup(appId)] as const));
  return Object.fromEntries(read);
}

/**
 * Switches FSR 4 on in a game: a build that picks the model, unless the game runs one already, and
 * ORIGAMI's words in front of its launch options. Fails when Steam does not take them; the game is
 * then as it was.
 */
export async function turnOn(appId: number, state: Fsr4State, mark: boolean): Promise<void> {
  const need = buildNeed(state.builds);
  if (need.kind !== "ready" || !state.library) throw new Error("FSR 4 has not all it needs yet");
  const setup = await gameSetup(appId);
  if (setup === null) throw new Error("Steam did not tell of the game");
  const picks = state.builds.some((build) => build.seen && build.name === setup.tool);
  const tool = picks ? setup.tool : need.build.name;
  // Told first: whatever happens next, the backend knows which build to give back.
  await backend.fsr4Enabled(appId, setup.chosen ? setup.tool : null);
  if (!picks) window.SteamClient.Apps.SpecifyCompatTool(appId, tool);
  setLaunchOptions(appId, withFsr4(setup.options, state.libraryPath, mark));
  const taken = await appDetailsWhen(
    appId,
    (details) => details.strCompatToolName === tool && hasFsr4(details.strLaunchOptions, state.libraryPath),
    CHANGE_WAIT_MS,
  );
  if (taken !== null) return;
  await turnOff(appId, await backend.getFsr4());
  throw new Error("Steam did not take the Proton build or the launch options");
}

/** Switches FSR 4 off in a game: its launch options without ORIGAMI's words, and the build it had. */
export async function turnOff(appId: number, state: Fsr4State): Promise<void> {
  const setup = await gameSetup(appId);
  if (setup === null) throw new Error("Steam did not tell of the game");
  setLaunchOptions(appId, withoutFsr4(setup.options, state.libraryPath));
  // A game ORIGAMI has no record of keeps its build: nothing tells what it had.
  const record = state.enabled.find((game) => game.appId === appId);
  // An empty name gives the choice back to Steam.
  if (record !== undefined) window.SteamClient.Apps.SpecifyCompatTool(appId, record.tool ?? "");
  // The build comes back a moment after the launch options: both are waited for, so the row names
  // the build the game runs from now on.
  const back = (details: SetupDetails) => {
    if (hasFsr4(details.strLaunchOptions, state.libraryPath)) return false;
    if (record === undefined) return true;
    return record.tool === null ? !readSetup(details).chosen : details.strCompatToolName === record.tool;
  };
  if ((await appDetailsWhen(appId, back, CHANGE_WAIT_MS)) === null) {
    throw new Error("Steam did not give the game its launch options and Proton build back");
  }
  await backend.fsr4Disabled(appId);
}

/**
 * Gives the newest build Steam knows to the games ORIGAMI had put on an older one: after an update of
 * GE-Proton they would stay where they were. A game the user had put on its build themselves keeps
 * it. Returns how many games moved.
 */
export async function moveToNewest(state: Fsr4State): Promise<number> {
  const need = buildNeed(state.builds);
  if (need.kind !== "ready") return 0;
  const older = state.builds.slice(state.builds.indexOf(need.build) + 1).map((build) => build.name);
  let moved = 0;
  for (const { appId, tool: chosen } of state.enabled) {
    const setup = await gameSetup(appId);
    if (setup === null || !hasFsr4(setup.options, state.libraryPath)) continue;
    if (!older.includes(setup.tool) || setup.tool === chosen) continue;
    window.SteamClient.Apps.SpecifyCompatTool(appId, need.build.name);
    const newest = (details: SetupDetails) => details.strCompatToolName === need.build.name;
    if ((await appDetailsWhen(appId, newest, CHANGE_WAIT_MS)) !== null) moved += 1;
  }
  return moved;
}

/** Puts AMD's mark into the launch options of the games with FSR 4, or takes it out. */
export async function setMark(state: Fsr4State, mark: boolean): Promise<void> {
  for (const { appId } of state.games ?? []) {
    const setup = await gameSetup(appId);
    if (setup === null || !hasFsr4(setup.options, state.libraryPath)) continue;
    setLaunchOptions(appId, withFsr4(setup.options, state.libraryPath, mark));
  }
}

/**
 * Switches FSR 4 off in every game ORIGAMI switched it on in, for "restore everything". A game
 * Steam does not answer for stays in the backend's journal, and so on the list of changes.
 */
export async function turnOffEverywhere(): Promise<void> {
  const state = await backend.getFsr4();
  for (const { appId } of state.enabled) {
    try {
      await turnOff(appId, state);
    } catch (error) {
      console.warn(`ORIGAMI: FSR 4 stays on in game ${appId}`, error);
    }
  }
}

/** Steam reads its list of Proton builds as it starts; its interface comes back in half a minute. */
export function restartSteam(): void {
  window.SteamClient.User.StartRestart(false);
}

export type ReleaseState =
  | { status: "idle" }
  | { status: "asking" }
  | { status: "known"; release: ProtonRelease }
  /** No answer from GitHub, or one without a release that picks the model. */
  | { status: "failed" };

/** GE-Proton's latest release, kept while ORIGAMI runs, so the screen names it again when it reopens. */
export const latestBuild = createStore<ReleaseState>({ status: "idle" });

/** Asks GitHub for GE-Proton's latest release: its name, the size of its archive and its SHA-256. */
export async function askLatestBuild(): Promise<void> {
  if (latestBuild.get().status === "asking") return;
  latestBuild.set({ status: "asking" });
  try {
    const response = await fetch(LATEST_BUILD, {
      headers: { Accept: "application/vnd.github+json" },
      signal: AbortSignal.timeout(RELEASE_WAIT_MS),
    });
    if (!response.ok) throw new Error(`GitHub answered ${response.status}`);
    latestBuild.set({ status: "known", release: readBuildRelease((await response.json()) as GitHubBuild) });
  } catch (error) {
    console.warn("ORIGAMI: cannot ask for the latest GE-Proton", error);
    latestBuild.set({ status: "failed" });
  }
}
