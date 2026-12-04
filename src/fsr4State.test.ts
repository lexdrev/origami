// SPDX-FileCopyrightText: 2026 Alexander Derevyanko (lexdrev)
// SPDX-License-Identifier: GPL-3.0-or-later

import { afterEach, describe, expect, it, vi } from "vitest";

import type { Fsr4Game, Fsr4State, Info } from "./backend";
import { actionError, fsr4State, info, refreshFsr4, restoreAll, scanFsr4, settings } from "./state";

// The backend, which Decky reaches only inside Steam: its answers are set by each test.
const fake = vi.hoisted(() => {
  const state: { calls: string[]; failing: boolean } = { calls: [], failing: false };
  return state;
});

const GAMES: Fsr4Game[] = [{ appId: 1817070, name: "Marvel's Spider-Man Remastered", anticheat: false }];

function answer(games: Fsr4Game[] | null): Fsr4State {
  const idle = { step: "idle", came: 0, size: 0, failure: null } as const;
  return {
    games,
    builds: [],
    library: false,
    libraryPath: "/home/deck/homebrew/data/Origami/fsr4/amdxcffx64.dll",
    librarySize: 85_684_104,
    enabled: [],
    running: [],
    worked: [],
    libraryFetch: idle,
    buildFetch: idle,
  };
}

vi.mock("./backend", () => ({
  backend: {
    getFsr4: () => Promise.resolve(answer(null)),
    scanFsr4: () =>
      fake.failing ? Promise.reject(new Error("Steam's folder is closed")) : Promise.resolve(answer(GAMES)),
    restoreAll: () => {
      fake.calls.push("backend: restore everything");
      return Promise.resolve({});
    },
    getChanges: () => Promise.resolve([]),
    getGyro: () => Promise.resolve({}),
    getPower: () => Promise.resolve({}),
    getSound: () => Promise.resolve({}),
    getSharpness: () => Promise.resolve({}),
  },
}));

vi.mock("./fsr4Steam", () => ({
  turnOffEverywhere: () => {
    fake.calls.push("steam: FSR 4 off in every game");
    return Promise.resolve();
  },
}));

afterEach(() => {
  fsr4State.set({ status: "loading" });
  info.set({ status: "loading" });
  settings.set({ status: "loading" });
  actionError.set(null);
  Object.assign(fake, { calls: [], failing: false });
});

describe("what the FSR 4 screen shows between its looks for games", () => {
  it("keeps the games found when an answer comes without them", async () => {
    await scanFsr4();
    await refreshFsr4();

    const shown = fsr4State.get();
    expect(shown.status === "ready" && shown.value.games).toEqual(GAMES);
  });

  it("has no games until they are looked for", async () => {
    await refreshFsr4();

    const shown = fsr4State.get();
    expect(shown.status === "ready" && shown.value.games).toBeNull();
  });

  it("keeps the error of a look that failed", async () => {
    fake.failing = true;
    await scanFsr4();
    await refreshFsr4();

    expect(fsr4State.get()).toEqual({ status: "failed", error: "Steam's folder is closed" });
  });
});

describe("restoring everything", () => {
  it("switches FSR 4 off in the games through Steam before the backend restores", async () => {
    info.set({ status: "ready", value: { fsr4: true } as Info });

    expect(await restoreAll()).toBe(true);

    expect(fake.calls).toEqual(["steam: FSR 4 off in every game", "backend: restore everything"]);
  });

  it("leaves Steam alone on a console without FSR 4", async () => {
    info.set({ status: "ready", value: { fsr4: false } as Info });

    expect(await restoreAll()).toBe(true);

    expect(fake.calls).toEqual(["backend: restore everything"]);
  });
});
